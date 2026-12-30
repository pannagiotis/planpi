/* WebP pictures: lossy ones (VP8, RFC 6386), lossless ones (VP8L, RFC 9649), see-through
 * ones; of moving ones the first picture. The data comes from strangers: past its end there
 * are zeros, and every index that is read from it is checked before use. */
#pragma GCC diagnostic ignored "-Wparentheses"            /* a + b >> 3 is all over this format */
#pragma GCC diagnostic ignored "-Wmissing-braces"
#include <string.h>
#include "image.h"
#include "webptables.h"

static const char damaged[] = "damaged", no_memory[] = "too large for the memory", unknown[] = "of an unknown kind";
enum { MAX_AREA = 16 << 20 };

static uint32_t le16(const uint8_t *p) { return p[0] | p[1] << 8; }
static uint32_t le24(const uint8_t *p) { return p[0] | p[1] << 8 | p[2] << 16; }
static uint32_t le32(const uint8_t *p) { return le24(p) | (uint32_t)p[3] << 24; }
static uint8_t clamp(int v) { return v < 0 ? 0 : v > 255 ? 255 : v; }

/* ---- VP8 ---- */
struct bools { const uint8_t *p, *end; uint32_t value; int range, bits; };  /* range: less one */

static void bools_open(struct bools *b, const uint8_t *p, const uint8_t *end) { *b = (struct bools){ .p = p, .end = end, .range = 254, .bits = -8 }; }
static inline int get(struct bools *b, int prob) {
    int range = b->range;
    if (b->bits < 0) {
        for (int i = 0; i < 2; i++) b->value = b->value << 8 | (b->p < b->end ? *b->p++ : 0);
        b->bits += 16;
    }
    int split = range * prob >> 8, bit = (b->value >> b->bits) > (uint32_t)split;
    if (bit) { range -= split; b->value -= (uint32_t)(split + 1) << b->bits; }
    else range = split + 1;
    int shift = __builtin_clz(range) - 24;
    b->bits -= shift;
    b->range = (range << shift) - 1;
    return bit;
}
static int get_bits(struct bools *b, int n) { int v = 0; while (n--) v = v << 1 | get(b, 128); return v; }
static int get_signed(struct bools *b, int n) { int v = get_bits(b, n); return get(b, 128) ? -v : v; }
static int get_maybe(struct bools *b, int n) { return get(b, 128) ? get_signed(b, n) : 0; }

struct quant { int y1[2], y2[2], uv[2]; };
struct vp8 {
    struct bools head, parts[8];
    int w, h, mw, mh, part_mask;
    bool segments, map, absolute, simple, deltas, skips;
    int q[4], level[4], segment_probs[3], filter, sharpness, ref_delta, mode_delta, skip_prob;
    struct quant quants[4];
    uint8_t probs[4][8][3][11];
    uint8_t *planes, *y, *u, *v;                /* with a pixel around them */
    int ys, uvs;
    uint8_t *top_modes, *top_nz, *infos;        /* 4 and 9 for each column; for each macroblock: segment, small blocks, inner edges */
    uint8_t left_modes[4], left_nz[9];
};
enum { DC, TM, VE, HE, LD, RD, VR, VL, HD, HU };

static int coefficients(struct bools *b, uint8_t probs[8][3][11], int context, const int *quant, int n, int16_t *out) {
    static const uint8_t bands[17] = { 0, 1, 2, 3, 6, 4, 5, 6, 6, 6, 6, 6, 6, 6, 6, 7, 0 }, zigzag[16] = { 0, 1, 4, 8, 5, 2, 3, 6, 9, 12, 13, 10, 7, 11, 14, 15 };
    static const uint8_t large[4][12] = { { 173, 148, 140, 0 }, { 176, 155, 140, 135, 0 }, { 180, 157, 141, 134, 130, 0 }, { 254, 254, 243, 230, 196, 177, 153, 140, 133, 130, 129, 0 } };
    const uint8_t *p = probs[bands[n]][context];
    while (n < 16) {
        if (!get(b, p[0])) return n;
        while (!get(b, p[1])) { if (++n == 16) return 16; p = probs[bands[n]][0]; }
        int v;
        if (!get(b, p[2])) { v = 1; context = 1; }
        else {
            context = 2;
            if (!get(b, p[3])) v = !get(b, p[4]) ? 2 : 3 + get(b, p[5]);
            else if (!get(b, p[6])) {
                if (!get(b, p[7])) v = 5 + get(b, 159);
                else { v = 7 + 2 * get(b, 165); v += get(b, 145); }
            } else {
                int kind = get(b, p[8]) * 2;
                kind += get(b, p[9 + kind / 2]);
                v = 0;
                for (const uint8_t *q = large[kind]; *q; q++) v += v + get(b, *q);
                v += 3 + (8 << kind);
            }
        }
        out[zigzag[n]] = (get(b, 128) ? -v : v) * quant[n > 0];
        p = probs[bands[++n]][context];
    }
    return 16;
}

static int mul1(int a) { return (a * 20091 >> 16) + a; }
static int mul2(int a) { return a * 35468 >> 16; }
static void add_block(const int16_t *in, uint8_t *to, int stride) {
    int t[16];
    for (int i = 0; i < 4; i++) {
        int a = in[i] + in[8 + i], b = in[i] - in[8 + i], c = mul2(in[4 + i]) - mul1(in[12 + i]), d = mul1(in[4 + i]) + mul2(in[12 + i]);
        t[i * 4] = a + d; t[i * 4 + 1] = b + c; t[i * 4 + 2] = b - c; t[i * 4 + 3] = a - d;
    }
    for (int i = 0; i < 4; i++, to += stride) {
        int dc = t[i] + 4, a = dc + t[8 + i], b = dc - t[8 + i], c = mul2(t[4 + i]) - mul1(t[12 + i]), d = mul1(t[4 + i]) + mul2(t[12 + i]);
        to[0] = clamp(to[0] + (a + d >> 3)); to[1] = clamp(to[1] + (b + c >> 3)); to[2] = clamp(to[2] + (b - c >> 3)); to[3] = clamp(to[3] + (a - d >> 3));
    }
}
static void spread_dc(const int16_t *in, int16_t *out) {        /* the Walsh-Hadamard transform: a DC for each of the 16 blocks */
    int t[16];
    for (int i = 0; i < 4; i++) {
        int a0 = in[i] + in[12 + i], a1 = in[4 + i] + in[8 + i], a2 = in[4 + i] - in[8 + i], a3 = in[i] - in[12 + i];
        t[i] = a0 + a1; t[8 + i] = a0 - a1; t[4 + i] = a3 + a2; t[12 + i] = a3 - a2;
    }
    for (int i = 0; i < 4; i++, out += 64) {
        int dc = t[i * 4] + 3, a0 = dc + t[i * 4 + 3], a1 = t[i * 4 + 1] + t[i * 4 + 2], a2 = t[i * 4 + 1] - t[i * 4 + 2], a3 = dc - t[i * 4 + 3];
        out[0] = a0 + a1 >> 3; out[16] = a3 + a2 >> 3; out[32] = a0 - a1 >> 3; out[48] = a3 - a2 >> 3;
    }
}

static void predict(uint8_t *p, int stride, int size, int mode, bool has_top, bool has_left) {
    const uint8_t *top = p - stride;
    if (mode == TM) {
        for (int y = 0; y < size; y++, p += stride) { int d = p[-1] - top[-1]; for (int x = 0; x < size; x++) p[x] = clamp(top[x] + d); }
        return;
    }
    int sum = 0, n = 0;
    if (mode == DC) {
        if (has_top) { for (int i = 0; i < size; i++) sum += top[i]; n += size; }
        if (has_left) { for (int i = 0; i < size; i++) sum += p[i * stride - 1]; n += size; }
        sum = n ? (sum + n / 2) / n : 128;
    }
    for (int y = 0; y < size; y++, p += stride) { if (mode == VE) memcpy(p, top, size); else memset(p, mode == DC ? sum : p[-1], size); }
}
#define A2(a, b) ((a) + (b) + 1 >> 1)
#define A3(a, b, c) ((a) + 2 * (b) + (c) + 2 >> 2)
static void predict_small(uint8_t *p, int s, int mode, const uint8_t *more) {   /* more: the 4 pixels above, at the right */
    const uint8_t *top = p - s;
    int X = top[-1], A = top[0], B = top[1], C = top[2], D = top[3], E = more[0], F = more[1], G = more[2], H = more[3], I = p[-1], J = p[s - 1], K = p[2 * s - 1], L = p[3 * s - 1];
#define P(x, y) p[(x) + (y) * s]
    switch (mode) {
    case DC: { int v = A + B + C + D + I + J + K + L + 4 >> 3; for (int y = 0; y < 4; y++) memset(p + y * s, v, 4); break; }
    case TM: predict(p, s, 4, TM, true, true); break;
    case VE: { uint8_t v[4] = { A3(X, A, B), A3(A, B, C), A3(B, C, D), A3(C, D, E) }; for (int y = 0; y < 4; y++) memcpy(p + y * s, v, 4); break; }
    case HE: memset(p, A3(X, I, J), 4); memset(p + s, A3(I, J, K), 4); memset(p + 2 * s, A3(J, K, L), 4); memset(p + 3 * s, A3(K, L, L), 4); break;
    case RD:
        P(0, 3) = A3(J, K, L); P(1, 3) = P(0, 2) = A3(I, J, K); P(2, 3) = P(1, 2) = P(0, 1) = A3(X, I, J); P(3, 3) = P(2, 2) = P(1, 1) = P(0, 0) = A3(A, X, I);
        P(3, 2) = P(2, 1) = P(1, 0) = A3(B, A, X); P(3, 1) = P(2, 0) = A3(C, B, A); P(3, 0) = A3(D, C, B); break;
    case LD:
        P(0, 0) = A3(A, B, C); P(1, 0) = P(0, 1) = A3(B, C, D); P(2, 0) = P(1, 1) = P(0, 2) = A3(C, D, E); P(3, 0) = P(2, 1) = P(1, 2) = P(0, 3) = A3(D, E, F);
        P(3, 1) = P(2, 2) = P(1, 3) = A3(E, F, G); P(3, 2) = P(2, 3) = A3(F, G, H); P(3, 3) = A3(G, H, H); break;
    case VR:
        P(0, 0) = P(1, 2) = A2(X, A); P(1, 0) = P(2, 2) = A2(A, B); P(2, 0) = P(3, 2) = A2(B, C); P(3, 0) = A2(C, D); P(0, 3) = A3(K, J, I); P(0, 2) = A3(J, I, X);
        P(0, 1) = P(1, 3) = A3(I, X, A); P(1, 1) = P(2, 3) = A3(X, A, B); P(2, 1) = P(3, 3) = A3(A, B, C); P(3, 1) = A3(B, C, D); break;
    case VL:
        P(0, 0) = A2(A, B); P(1, 0) = P(0, 2) = A2(B, C); P(2, 0) = P(1, 2) = A2(C, D); P(3, 0) = P(2, 2) = A2(D, E); P(0, 1) = A3(A, B, C); P(1, 1) = P(0, 3) = A3(B, C, D);
        P(2, 1) = P(1, 3) = A3(C, D, E); P(3, 1) = P(2, 3) = A3(D, E, F); P(3, 2) = A3(E, F, G); P(3, 3) = A3(F, G, H); break;
    case HU:
        P(0, 0) = A2(I, J); P(2, 0) = P(0, 1) = A2(J, K); P(2, 1) = P(0, 2) = A2(K, L); P(1, 0) = A3(I, J, K); P(3, 0) = P(1, 1) = A3(J, K, L); P(3, 1) = P(1, 2) = A3(K, L, L);
        P(3, 2) = P(2, 2) = P(0, 3) = P(1, 3) = P(2, 3) = P(3, 3) = L; break;
    default:
        P(0, 0) = P(2, 1) = A2(I, X); P(0, 1) = P(2, 2) = A2(J, I); P(0, 2) = P(2, 3) = A2(K, J); P(0, 3) = A2(L, K); P(3, 0) = A3(A, B, C); P(2, 0) = A3(X, A, B);
        P(1, 0) = P(3, 1) = A3(I, X, A); P(1, 1) = P(3, 2) = A3(J, I, X); P(1, 2) = P(3, 3) = A3(K, J, I); P(1, 3) = A3(L, K, J); break;
    }
}

static int small_mode(struct bools *b, const uint8_t *p) {
    if (!get(b, p[0])) return DC;
    if (!get(b, p[1])) return TM;
    if (!get(b, p[2])) return VE;
    if (!get(b, p[3])) return !get(b, p[4]) ? HE : !get(b, p[5]) ? RD : VR;
    return !get(b, p[6]) ? LD : !get(b, p[7]) ? VL : !get(b, p[8]) ? HD : HU;
}
static void macroblock(struct vp8 *d, int mx, int my) {
    struct bools *b = &d->head, *t = &d->parts[my & d->part_mask];
    uint8_t *top_modes = d->top_modes + mx * 4, *top = d->top_nz + mx * 9, *left = d->left_nz, *info = d->infos + (my * d->mw + mx) * 3, modes[16];
    int segment = 0, mode = 0;
    if (d->map) segment = !get(b, d->segment_probs[0]) ? get(b, d->segment_probs[1]) : 2 + get(b, d->segment_probs[2]);
    bool skip = d->skips && get(b, d->skip_prob), small = !get(b, 145);
    if (!small) {
        mode = get(b, 156) ? get(b, 128) ? TM : HE : get(b, 163) ? VE : DC;
        memset(top_modes, mode, 4);
        memset(d->left_modes, mode, 4);
    } else for (int y = 0; y < 4; y++) for (int x = 0; x < 4; x++) modes[y * 4 + x] = top_modes[x] = d->left_modes[y] = small_mode(b, vp8_modes[top_modes[x]][d->left_modes[y]]);
    int uv_mode = !get(b, 142) ? DC : !get(b, 114) ? VE : get(b, 183) ? TM : HE;

    int16_t c[25][16];
    uint32_t used = 0;                          /* a bit for each block with something in it */
    const struct quant *q = &d->quants[segment];
    if (skip) {
        memset(top, 0, 8);
        memset(left, 0, 8);
        if (!small) top[8] = left[8] = 0;
    } else {
        memset(c, 0, sizeof c);
        int first = 0, type = 3;
        if (!small) {
            top[8] = left[8] = coefficients(t, d->probs[1], top[8] + left[8], q->y2, 0, c[24]) > 0;
            if (top[8]) spread_dc(c[24], c[0]);
            first = 1;
            type = 0;
        }
        for (int i = 0; i < 16; i++) {
            uint8_t *a = &top[i & 3], *l = &left[i >> 2];
            int n = coefficients(t, d->probs[type], *a + *l, q->y1, first, c[i]);
            *a = *l = n > first;
            if (n > first || c[i][0]) used |= 1u << i;
        }
        for (int i = 16; i < 24; i++) {
            uint8_t *a = &top[4 + (i - 16 >> 2) * 2 + (i & 1)], *l = &left[4 + (i - 16 >> 2) * 2 + (i >> 1 & 1)];
            *a = *l = coefficients(t, d->probs[2], *a + *l, q->uv, 0, c[i]) > 0;
            if (*a) used |= 1u << i;
        }
    }
    info[0] = segment;
    info[1] = small;
    info[2] = small || used;

    int s = d->ys;
    uint8_t *y = d->y + my * 16 * s + mx * 16;
    if (small) {
        uint8_t more[4];
        if (my && mx == d->mw - 1) memset(more, 127, 4); else memcpy(more, y - s + 16, 4);
        for (int i = 0; i < 16; i++) {
            uint8_t *p = y + (i >> 2) * 4 * s + (i & 3) * 4;
            predict_small(p, s, modes[i], (i & 3) == 3 ? more : p - s + 4);
            if (used >> i & 1) add_block(c[i], p, s);
        }
    } else {
        predict(y, s, 16, mode, my > 0, mx > 0);
        for (int i = 0; i < 16; i++) if (used >> i & 1) add_block(c[i], y + (i >> 2) * 4 * s + (i & 3) * 4, s);
    }
    for (int k = 0; k < 2; k++) {
        uint8_t *p = (k ? d->v : d->u) + my * 8 * d->uvs + mx * 8;
        predict(p, d->uvs, 8, uv_mode, my > 0, mx > 0);
        for (int i = 0; i < 4; i++) if (used >> (16 + k * 4 + i) & 1) add_block(c[16 + k * 4 + i], p + (i >> 1) * 4 * d->uvs + (i & 1) * 4, d->uvs);
    }
}

/* The filters: s goes across the edge, along it is step. */
static inline int near(int a, int b) { return a < b ? b - a : a - b; }
static inline int small8(int v) { return v < -128 ? -128 : v > 127 ? 127 : v; }
static inline int small5(int v) { return v < -16 ? -16 : v > 15 ? 15 : v; }
static void filter2(uint8_t *p, int s) {
    int a = 3 * (p[0] - p[-s]) + small8(p[-2 * s] - p[s]);
    p[-s] = clamp(p[-s] + small5(a + 3 >> 3));
    p[0] = clamp(p[0] - small5(a + 4 >> 3));
}
static void filter_simple(uint8_t *p, int s, int step, int limit) {
    limit = 2 * limit + 1;
    for (int i = 0; i < 16; i++, p += step) if (4 * near(p[-s], p[0]) + near(p[-2 * s], p[s]) <= limit) filter2(p, s);
}
static void filter_edge(uint8_t *p, int s, int step, int n, int limit, int inner, int high, bool outside) {
    limit = 2 * limit + 1;
    for (; n--; p += step) {
        int p3 = p[-4 * s], p2 = p[-3 * s], p1 = p[-2 * s], p0 = p[-s], q0 = p[0], q1 = p[s], q2 = p[2 * s], q3 = p[3 * s];
        if (4 * near(p0, q0) + near(p1, q1) > limit || near(p3, p2) > inner || near(p2, p1) > inner || near(p1, p0) > inner || near(q3, q2) > inner || near(q2, q1) > inner || near(q1, q0) > inner) continue;
        if (near(p1, p0) > high || near(q1, q0) > high) filter2(p, s);
        else if (outside) {
            int a = small8(3 * (q0 - p0) + small8(p1 - q1)), a1 = 27 * a + 63 >> 7, a2 = 18 * a + 63 >> 7, a3 = 9 * a + 63 >> 7;
            p[-3 * s] = clamp(p2 + a3); p[-2 * s] = clamp(p1 + a2); p[-s] = clamp(p0 + a1);
            p[0] = clamp(q0 - a1); p[s] = clamp(q1 - a2); p[2 * s] = clamp(q2 - a3);
        } else {
            int a = 3 * (q0 - p0), a1 = small5(a + 4 >> 3), a2 = small5(a + 3 >> 3), a3 = a1 + 1 >> 1;
            p[-2 * s] = clamp(p1 + a3); p[-s] = clamp(p0 + a2); p[0] = clamp(q0 - a1); p[s] = clamp(q1 - a3);
        }
    }
}
static void filter_all(struct vp8 *d) {
    for (int my = 0; my < d->mh; my++) for (int mx = 0; mx < d->mw; mx++) {
        const uint8_t *info = d->infos + (my * d->mw + mx) * 3;
        int level = d->segments ? d->level[info[0]] + (d->absolute ? 0 : d->filter) : d->filter;
        if (d->deltas) level += d->ref_delta + (info[1] ? d->mode_delta : 0);
        level = level < 0 ? 0 : level > 63 ? 63 : level;
        if (!level) continue;
        int inner = level;
        if (d->sharpness) { inner >>= d->sharpness > 4 ? 2 : 1; if (inner > 9 - d->sharpness) inner = 9 - d->sharpness; }
        if (inner < 1) inner = 1;
        int limit = 2 * level + inner, high = level >= 40 ? 2 : level >= 15 ? 1 : 0, s = d->ys, c = d->uvs;
        uint8_t *y = d->y + my * 16 * s + mx * 16, *uv[2] = { d->u + my * 8 * c + mx * 8, d->v + my * 8 * c + mx * 8 };
        for (int turn = 0; turn < 2; turn++) {  /* the edges on the left, then those above */
            int across = turn ? s : 1, along = turn ? 1 : s, ca = turn ? c : 1, cl = turn ? 1 : c;
            if (turn ? my : mx) {
                if (d->simple) filter_simple(y, across, along, limit + 4);
                else {
                    filter_edge(y, across, along, 16, limit + 4, inner, high, true);
                    for (int k = 0; k < 2; k++) filter_edge(uv[k], ca, cl, 8, limit + 4, inner, high, true);
                }
            }
            if (!info[2]) continue;
            for (int i = 4; i < 16; i += 4) if (d->simple) filter_simple(y + i * across, across, along, limit); else filter_edge(y + i * across, across, along, 16, limit, inner, high, false);
            for (int k = 0; k < 2 && !d->simple; k++) filter_edge(uv[k] + 4 * ca, ca, cl, 8, limit, inner, high, false);
        }
    }
}

static int bounded(int v, int most) { return v < 0 ? 0 : v > most ? most : v; }
static bool vp8_size(const uint8_t *p, size_t size, int *w, int *h) {
    if (size < 10 || (p[0] & 1) || p[3] != 0x9D || p[4] != 1 || p[5] != 0x2A) return false;
    *w = le16(p + 6) & 0x3FFF;
    *h = le16(p + 8) & 0x3FFF;
    return *w && *h;
}
static const char *vp8_open(struct vp8 *d, const uint8_t *p, size_t size) {
    const uint8_t *end = p + size;
    struct bools *b = &d->head;
    if (!vp8_size(p, size, &d->w, &d->h)) return damaged;
    size_t first = le24(p) >> 5;
    p += 10;
    if (first > (size_t)(end - p)) return damaged;
    bools_open(b, p, p + first);
    p += first;
    get_bits(b, 2);                             /* color space, clamping */
    d->segments = get(b, 128);
    for (int i = 0; i < 3; i++) d->segment_probs[i] = 255;
    if (d->segments) {
        d->map = get(b, 128);
        if (get(b, 128)) {
            d->absolute = get(b, 128);
            for (int i = 0; i < 4; i++) d->q[i] = get_maybe(b, 7);
            for (int i = 0; i < 4; i++) d->level[i] = get_maybe(b, 6);
        }
        if (d->map) for (int i = 0; i < 3; i++) if (get(b, 128)) d->segment_probs[i] = get_bits(b, 8);
    }
    d->simple = get(b, 128);
    d->filter = get_bits(b, 6);
    d->sharpness = get_bits(b, 3);
    d->deltas = get(b, 128);
    if (d->deltas && get(b, 128)) {
        int v[8] = { 0 };
        for (int i = 0; i < 8; i++) v[i] = get_maybe(b, 6);
        d->ref_delta = v[0];
        d->mode_delta = v[4];
    }
    int parts = 1 << get_bits(b, 2);
    d->part_mask = parts - 1;
    if (end - p < 3 * (parts - 1)) return damaged;
    const uint8_t *sizes = p;
    p += 3 * (parts - 1);
    for (int i = 0; i < parts; i++) {
        size_t n = end - p;
        if (i < parts - 1 && le24(sizes + 3 * i) < n) n = le24(sizes + 3 * i);
        bools_open(&d->parts[i], p, p + n);
        p += n;
    }
    int base = get_bits(b, 7), delta[5];
    for (int i = 0; i < 5; i++) delta[i] = get_maybe(b, 4);
    for (int i = 0; i < 4; i++) {
        int q = d->segments ? d->q[i] + (d->absolute ? 0 : base) : base;
        struct quant *m = &d->quants[i];
        m->y1[0] = vp8_dc[bounded(q + delta[0], 127)];
        m->y1[1] = vp8_ac[bounded(q, 127)];
        m->y2[0] = vp8_dc[bounded(q + delta[1], 127)] * 2;
        m->y2[1] = vp8_ac[bounded(q + delta[2], 127)] * 155 / 100;
        if (m->y2[1] < 8) m->y2[1] = 8;
        m->uv[0] = vp8_dc[bounded(q + delta[3], 117)];
        m->uv[1] = vp8_ac[bounded(q + delta[4], 127)];
    }
    get(b, 128);
    memcpy(d->probs, vp8_defaults, sizeof d->probs);
    for (int i = 0; i < 4; i++) for (int j = 0; j < 8; j++) for (int k = 0; k < 3; k++) for (int t = 0; t < 11; t++) if (get(b, vp8_updates[i][j][k][t])) d->probs[i][j][k][t] = get_bits(b, 8);
    d->skips = get(b, 128);
    if (d->skips) d->skip_prob = get_bits(b, 8);

    d->mw = d->w + 15 >> 4;
    d->mh = d->h + 15 >> 4;
    d->ys = d->mw * 16 + 8;
    d->uvs = d->mw * 8 + 8;
    size_t ysize = (size_t)d->ys * (d->mh * 16 + 1) + 8, uvsize = (size_t)d->uvs * (d->mh * 8 + 1) + 8, modes = d->mw * 4, nz = d->mw * 9;
    d->planes = image_alloc(ysize + 2 * uvsize + modes + nz + (size_t)d->mw * d->mh * 3);
    if (!d->planes) return no_memory;
    d->top_modes = d->planes + ysize + 2 * uvsize;
    d->top_nz = d->top_modes + modes;
    d->infos = d->top_nz + nz;
    d->y = d->planes + d->ys + 1;
    d->u = d->planes + ysize + d->uvs + 1;
    d->v = d->u + uvsize;
    for (int k = 0; k < 3; k++) {
        uint8_t *plane = k == 0 ? d->y : k == 1 ? d->u : d->v;
        int s = k ? d->uvs : d->ys;
        memset(plane - s - 1, 127, s);
        for (int y = 0; y < d->mh * (k ? 8 : 16); y++) plane[y * s - 1] = 129;
    }
    return NULL;
}
static void vp8_row(const struct vp8 *d, int y, uint8_t *out) {     /* 4 bytes a pixel; the last isn't touched */
    int cw = d->w + 1 >> 1, ch = d->h + 1 >> 1, cy = y >> 1, other = bounded(y & 1 ? cy + 1 : cy - 1, ch - 1);
    const uint8_t *l = d->y + y * d->ys, *u = d->u + cy * d->uvs, *v = d->v + cy * d->uvs, *u2 = d->u + other * d->uvs, *v2 = d->v + other * d->uvs;
    for (int x = 0; x < d->w; x++, out += 4) {
        int a = x >> 1, b = bounded(x & 1 ? a + 1 : a - 1, cw - 1);
        int cu = 9 * u[a] + 3 * (u[b] + u2[a]) + u2[b] + 8 >> 4, cv = 9 * v[a] + 3 * (v[b] + v2[a]) + v2[b] + 8 >> 4, light = l[x] * 19077 >> 8;
        out[0] = clamp(light + (cv * 26149 >> 8) - 14234 >> 6);
        out[1] = clamp(light - (cu * 6419 >> 8) - (cv * 13320 >> 8) + 8708 >> 6);
        out[2] = clamp(light + (cu * 33050 >> 8) - 17685 >> 6);
    }
}

/* ---- VP8L ---- */
struct bits { const uint8_t *p, *end; uint64_t value; int count; int past; };   /* past: how many zeros after the end */
struct code { uint16_t quick[128]; uint16_t limit[17], offset[17], *symbols; int single; };     /* quick: symbol << 4 | length */
struct group { struct code c[5]; };
struct lossless { struct bits b; };

static void more_bits(struct bits *b) {
    while (b->count <= 56) {
        if (b->p < b->end) b->value |= (uint64_t)*b->p++ << b->count; else b->past++;
        b->count += 8;
    }
}
static uint32_t take(struct bits *b, int n) {
    if (b->count < n) more_bits(b);
    uint32_t v = b->value & ((1ull << n) - 1);
    b->value >>= n;
    b->count -= n;
    return v;
}
static int reversed(int v, int n) { int out = 0; while (n--) { out = out << 1 | (v & 1); v >>= 1; } return out; }
static inline int symbol(struct bits *b, const struct code *c) {
    if (c->single >= 0) return c->single;
    if (b->count < 16) more_bits(b);
    int q = c->quick[b->value & 127];
    if (q) { b->value >>= q & 15; b->count -= q & 15; return q >> 4; }
    int v = 0;
    for (int n = 1; n < 16; n++) {
        v = v << 1 | (b->value >> (n - 1) & 1);
        if (v < c->limit[n]) { b->value >>= n; b->count -= n; return c->symbols[c->offset[n] + v - (c->limit[n] - (c->offset[n + 1] - c->offset[n]))]; }
    }
    b->value >>= 15;
    b->count -= 15;
    return 0;
}
/* lengths to codes. symbols has room for all of them. */
static bool build(struct code *c, const uint8_t *lengths, int size, uint16_t *symbols) {
    int counts[17] = { 0 }, used = 0, last = 0, next[17], total = 0;
    for (int i = 0; i < size; i++) if (lengths[i]) { counts[lengths[i]]++; used++; last = i; }
    memset(c, 0, sizeof *c);
    c->symbols = symbols;
    c->single = used == 1 ? last : used ? -1 : 0;
    if (used < 2) return used == 1;             /* none at all is refused */
    int v = 0;
    for (int n = 1; n < 16; n++) {
        v <<= 1;
        next[n] = v;
        c->offset[n] = total;
        v += counts[n];
        total += counts[n];
        if (v > 1 << n) return false;
        c->limit[n] = v;
    }
    c->offset[16] = total;
    if (v != 1 << 15) return false;             /* some codes would mean nothing */
    int place[17];
    for (int n = 1; n < 16; n++) place[n] = c->offset[n];
    for (int i = 0; i < size; i++) {
        int n = lengths[i];
        if (!n) continue;
        symbols[place[n]++] = i;
        int code = next[n]++;
        if (n <= 7) for (int k = reversed(code, n); k < 128; k += 1 << n) c->quick[k] = i << 4 | n;
    }
    return true;
}
static bool read_code(struct bits *b, struct code *c, int size, uint16_t *symbols, uint8_t *lengths) {
    static const uint8_t order[19] = { 17, 18, 0, 1, 2, 3, 4, 5, 16, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15 };
    memset(lengths, 0, size);
    if (take(b, 1)) {
        int two = take(b, 1), one = take(b, take(b, 1) ? 8 : 1);
        if (one >= size) return false;
        lengths[one] = 1;
        if (two) { int other = take(b, 8); if (other >= size) return false; lengths[other] = 1; }
        return build(c, lengths, size, symbols);
    }
    uint8_t first[19] = { 0 };
    uint16_t room[19];
    struct code how;
    for (int i = 0, n = 4 + take(b, 4); i < n; i++) first[order[i]] = take(b, 3);
    if (!build(&how, first, 19, room)) return false;
    int most = size, before = 8;
    if (take(b, 1)) { int n = 2 + 2 * take(b, 3); most = 2 + take(b, n); if (most > size) return false; }
    for (int i = 0; i < size && most--;) {
        int s = symbol(b, &how);
        if (s < 16) { lengths[i++] = s; if (s) before = s; continue; }
        int n = s == 16 ? 3 + take(b, 2) : s == 17 ? 3 + take(b, 3) : 11 + take(b, 7);
        if (n > size - i) return false;
        while (n--) lengths[i++] = s == 16 ? before : 0;
    }
    return b->past < 9 && build(c, lengths, size, symbols);
}
static int length_of(struct bits *b, int code) {
    if (code < 4) return code + 1;
    int extra = code - 2 >> 1;
    return ((2 + (code & 1)) << extra) + take(b, extra) + 1;
}

/* A picture in a picture: w * h numbers, alpha red green blue. main: it may have several groups of codes. */
static const char *read_pixels(struct lossless *d, int w, int h, bool main, uint32_t **out) {
    struct bits *b = &d->b;
    int cache_bits = 0, groups = 1, tile = 0, across = 0;
    uint32_t *map = NULL, *cache = NULL, *to = NULL;
    struct group *g = NULL;
    uint16_t *symbols = NULL;
    uint8_t *lengths = NULL;
    const char *wrong = NULL;
    if (take(b, 1) && ((cache_bits = take(b, 4)) < 1 || cache_bits > 11)) return damaged;
    if (main && take(b, 1)) {
        tile = 2 + take(b, 3);
        across = w + (1 << tile) - 1 >> tile;
        int down = h + (1 << tile) - 1 >> tile;
        if ((wrong = read_pixels(d, across, down, false, &map))) return wrong;
        for (int i = 0; i < across * down; i++) { map[i] = map[i] >> 8 & 0xFFFF; if ((int)map[i] >= groups) groups = map[i] + 1; }
    }
    int sizes[5] = { 280 + (cache_bits ? 1 << cache_bits : 0), 256, 256, 256, 40 }, all = sizes[0] + 3 * 256 + 40;
    g = image_alloc(groups * sizeof *g);
    symbols = image_alloc((size_t)groups * all * sizeof *symbols);
    lengths = image_alloc(sizes[0]);
    to = image_alloc((size_t)w * h * 4);
    if (cache_bits) cache = image_alloc(4 << cache_bits);
    if (!g || !symbols || !lengths || !to || (cache_bits && !cache)) { wrong = no_memory; goto done; }
    uint16_t *s = symbols;
    for (int i = 0; i < groups; i++) for (int k = 0; k < 5; s += sizes[k++]) if (!read_code(b, &g[i].c[k], sizes[k], s, lengths)) { wrong = damaged; goto done; }
    int total = w * h, cached = 0, x = 0, y = 0;
    const struct group *now = g;
#define KEEP_UP(n) if (cache_bits) while (cached < (n)) { cache[0x1E35A7BDu * to[cached] >> (32 - cache_bits)] = to[cached]; cached++; }
    for (int i = 0; i < total;) {
        if (map && (x & ((1 << tile) - 1)) == 0) now = &g[map[(y >> tile) * across + (x >> tile)]];
        int v = symbol(b, &now->c[0]), n = 1;
        if (v < 256) {
            uint32_t red = symbol(b, &now->c[1]), blue = symbol(b, &now->c[2]), alpha = symbol(b, &now->c[3]);
            to[i] = alpha << 24 | red << 16 | v << 8 | blue;
        } else if (v < 280) {
            n = length_of(b, v - 256);
            int far = length_of(b, symbol(b, &now->c[4]));
            if (far > 120) far -= 120;
            else { far = near_places[far - 1][0] + near_places[far - 1][1] * w; if (far < 1) far = 1; }
            if (far > i || n > total - i) { wrong = damaged; goto done; }
            for (int k = 0; k < n; k++) to[i + k] = to[i + k - far];
        } else {
            KEEP_UP(i);
            to[i] = cache[v - 280];
        }
        i += n;
        x += n;
        while (x >= w) { x -= w; y++; }
        if (n > 1 && map && i < total) now = &g[map[(y >> tile) * across + (x >> tile)]];
        if (b->past > 9) { wrong = i > w ? NULL : damaged; break; }         /* cut off: what is there */
    }
done:
    image_free(map);
    image_free(cache);
    image_free(g);
    image_free(symbols);
    image_free(lengths);
    if (wrong) { image_free(to); to = NULL; }
    *out = to;
    return wrong;
}

static uint32_t plus(uint32_t a, uint32_t b) { return ((a & 0xFF00FF00) + (b & 0xFF00FF00) & 0xFF00FF00) | ((a & 0xFF00FF) + (b & 0xFF00FF) & 0xFF00FF); }
static uint32_t half(uint32_t a, uint32_t b) { return ((a ^ b) >> 1 & 0x7F7F7F7F) + (a & b); }
static uint32_t guess(int mode, uint32_t L, uint32_t T, uint32_t TL, uint32_t TR) {
    switch (mode) {
    case 1: return L;
    case 2: return T;
    case 3: return TR;
    case 4: return TL;
    case 5: return half(half(L, TR), T);
    case 6: return half(L, TL);
    case 7: return half(L, T);
    case 8: return half(TL, T);
    case 9: return half(T, TR);
    case 10: return half(half(L, TL), half(T, TR));
    case 11: {
        int d = 0;
        for (int i = 0; i < 32; i += 8) d += near(T >> i & 255, TL >> i & 255) - near(L >> i & 255, TL >> i & 255);
        return d < 0 ? L : T;                   /* near(p, L) is |T - TL| */
    }
    case 12: case 13: {
        uint32_t out = 0, a = half(L, T);
        for (int i = 0; i < 32; i += 8) {
            int l = L >> i & 255, t = T >> i & 255, c = TL >> i & 255, m = a >> i & 255;
            out |= (uint32_t)clamp(mode == 12 ? l + t - c : m + (m - c) / 2) << i;
        }
        return out;
    }
    default: return 0xFF000000;
    }
}
static int part_of(int8_t a, int8_t b) { return a * b >> 5; }

static const char *vp8l_pixels(struct lossless *d, int w, int h, uint32_t **out) {
    struct { int type, bits, w; uint32_t *data; } t[4];
    int count = 0, seen = 0;
    const char *wrong = NULL;
    uint32_t *p = NULL;
    while (!wrong && take(&d->b, 1)) {
        int type = take(&d->b, 2);
        if (seen >> type & 1) { wrong = damaged; break; }
        seen |= 1 << type;
        t[count].type = type;
        t[count].w = w;
        t[count].bits = 0;
        t[count].data = NULL;
        if (type < 2) {
            int bits = t[count].bits = 2 + take(&d->b, 3), size = 1 << bits;
            wrong = read_pixels(d, w + size - 1 >> bits, h + size - 1 >> bits, false, &t[count].data);
        } else if (type == 3) {
            int n = 1 + take(&d->b, 8);
            uint32_t *read = NULL, *all;
            wrong = read_pixels(d, n, 1, false, &read);
            if (!wrong && !(all = t[count].data = image_alloc(256 * 4))) wrong = no_memory;
            if (!wrong) for (int i = 0; i < n; i++) all[i] = i ? plus(read[i], all[i - 1]) : read[i];
            image_free(read);
            t[count].bits = n <= 2 ? 3 : n <= 4 ? 2 : n <= 16 ? 1 : 0;
            w = w + (1 << t[count].bits) - 1 >> t[count].bits;
        }
        count++;
    }
    if (!wrong) wrong = read_pixels(d, w, h, true, &p);
    while (!wrong && count) {
        int type = t[--count].type, bits = t[count].bits, tw = t[count].w;
        const uint32_t *data = t[count].data;
        int across = tw + (1 << bits) - 1 >> bits;
        if (type == 2) for (int i = 0; i < tw * h; i++) { uint32_t g = p[i] >> 8 & 255; p[i] = plus(p[i], g << 16 | g); }
        else if (type == 0) {
            for (int y = 0, i = 0; y < h; y++) for (int x = 0; x < tw; x++, i++) {
                uint32_t v = !i ? 0xFF000000 : !y ? p[i - 1] : !x ? p[i - tw] : guess(data[(y >> bits) * across + (x >> bits)] >> 8 & 15, p[i - 1], p[i - tw], p[i - tw - 1], p[i - tw + 1]);
                p[i] = plus(p[i], v);
            }
        } else if (type == 1) {
            for (int y = 0, i = 0; y < h; y++) for (int x = 0; x < tw; x++, i++) {
                uint32_t m = data[(y >> bits) * across + (x >> bits)], v = p[i];
                int green = v >> 8 & 255, red = (v >> 16 & 255) + part_of(m, green) & 255, blue = (v & 255) + part_of(m >> 8, green) + part_of(m >> 16, red) & 255;
                p[i] = (v & 0xFF00FF00) | red << 16 | blue;
            }
        } else if (bits == 0) for (int i = 0; i < tw * h; i++) p[i] = data[p[i] >> 8 & 255];
        else {
            uint32_t *wide = image_alloc((size_t)tw * h * 4);
            if (!wide) { wrong = no_memory; count++; break; }
            int per = 8 >> bits, mask = (1 << per) - 1;
            for (int y = 0; y < h; y++) for (int x = 0; x < tw; x++) wide[y * tw + x] = data[p[y * across + (x >> bits)] >> 8 >> (x & ((1 << bits) - 1)) * per & mask];
            image_free(p);
            p = wide;
        }
        image_free(t[count].data);
    }
    while (count) image_free(t[--count].data);
    if (wrong) { image_free(p); p = NULL; }
    *out = p;
    return wrong;
}
static bool vp8l_size(const uint8_t *p, size_t size, int *w, int *h) {
    if (size < 5 || p[0] != 0x2F || p[4] >> 5) return false;
    uint32_t v = le32(p + 1);
    *w = (v & 0x3FFF) + 1;
    *h = (v >> 14 & 0x3FFF) + 1;
    return true;
}

/* How solid each pixel is, from an ALPH chunk; NULL if it can't be read. */
static uint8_t *read_alpha(const uint8_t *p, size_t size, int w, int h) {
    uint8_t *a = size ? image_alloc((size_t)w * h) : NULL;
    if (!a) return NULL;
    int how = p[0] & 3, filter = p[0] >> 2 & 3, total = w * h;
    p++;
    size--;
    if (how == 0) memcpy(a, p, size < (size_t)total ? size : (size_t)total);
    else {
        struct lossless d = { .b = { .p = p, .end = p + size } };
        uint32_t *pixels = NULL;
        if (how > 1 || vp8l_pixels(&d, w, h, &pixels)) { image_free(a); return NULL; }
        for (int i = 0; i < total; i++) a[i] = pixels[i] >> 8;
        image_free(pixels);
    }
    for (int y = 0, i = 0; filter && y < h; y++) for (int x = 0; x < w; x++, i++) {
        int l = x ? a[i - 1] : y ? a[i - w] : 0, t = y ? a[i - w] : l;
        a[i] += filter == 1 ? l : filter == 2 ? t : x && y ? clamp(l + t - a[i - w - 1]) : l;
    }
    return a;
}

/* ---- the file ---- */
struct file { int w, h, x, y, fw, fh; const uint8_t *picture, *alpha; size_t size, alpha_size; bool lossless; };    /* fw, fh: of the picture at x, y */

static bool chunks(struct file *f, const uint8_t *p, const uint8_t *end, bool inside) {
    while (end - p >= 8 && !f->picture) {
        size_t n = le32(p + 4), there = end - p - 8;
        const uint8_t *data = p + 8;
        bool all = n <= there;
        if (!all) n = there;                    /* cut off */
        if (!memcmp(p, "VP8 ", 4) || !memcmp(p, "VP8L", 4)) {
            f->lossless = p[3] == 'L';
            f->picture = data;
            f->size = n;
            if (!(f->lossless ? vp8l_size : vp8_size)(data, n, &f->fw, &f->fh)) return false;
        } else if (!memcmp(p, "ALPH", 4)) { f->alpha = data; f->alpha_size = n; }
        else if (!memcmp(p, "VP8X", 4) && n >= 10 && !inside) { f->w = le24(data + 4) + 1; f->h = le24(data + 7) + 1; }
        else if (!memcmp(p, "ANMF", 4) && n >= 16 && !inside) {
            f->x = le24(data) * 2;
            f->y = le24(data + 3) * 2;
            return chunks(f, data + 16, data + n, true);
        }
        if (!all) break;
        p = data + n + (n & 1);
        if (p > end) break;
    }
    return f->picture != NULL;
}
static bool file_open(struct file *f, const uint8_t *data, size_t size) {
    *f = (struct file){ 0 };
    if (size < 20 || memcmp(data, "RIFF", 4) || memcmp(data + 8, "WEBP", 4) || !chunks(f, data + 12, data + size, false)) return false;
    if (!f->w) { f->w = f->fw; f->h = f->fh; }
    return f->x <= f->w - f->fw && f->y <= f->h - f->fh;
}
bool webp_size(const uint8_t *data, size_t size, int *w, int *h) {
    struct file f;
    if (!file_open(&f, data, size)) return false;
    *w = f.w;
    *h = f.h;
    return true;
}

const char *webp_decode(const uint8_t *data, size_t size, void (*row)(void *arg, int y, const uint8_t *pixels), void *arg) {
    struct file f;
    if (!file_open(&f, data, size)) return unknown;
    if ((int64_t)f.w * f.h > MAX_AREA) return no_memory;
    const char *wrong = NULL;
    uint8_t *line = image_alloc((size_t)f.w * 4), *alpha = NULL;
    uint32_t *pixels = NULL;
    struct vp8 *d = NULL;
    if (!line) return no_memory;
    if (f.lossless) {
        struct lossless l = { .b = { .p = f.picture + 5, .end = f.picture + f.size } };
        wrong = vp8l_pixels(&l, f.fw, f.fh, &pixels);
    } else {
        d = image_alloc(sizeof *d);
        wrong = d ? vp8_open(d, f.picture, f.size) : no_memory;
        if (!wrong) {
            for (int my = 0; my < d->mh; my++) {
                memset(d->left_nz, 0, sizeof d->left_nz);
                memset(d->left_modes, 0, sizeof d->left_modes);
                for (int mx = 0; mx < d->mw; mx++) macroblock(d, mx, my);
            }
            filter_all(d);
            if (f.alpha) alpha = read_alpha(f.alpha, f.alpha_size, f.fw, f.fh);
        }
    }
    for (int y = 0; y < f.h && !wrong; y++) {
        int at = y - f.y;
        if (at < 0 || at >= f.fh) memset(line, 0, f.w * 4);
        else {
            uint8_t *p = line + f.x * 4;
            if (d) {
                vp8_row(d, at, p);
                for (int x = 0; x < f.fw; x++) p[x * 4 + 3] = alpha ? alpha[at * f.fw + x] : 255;
            } else for (int x = 0; x < f.fw; x++) {
                uint32_t v = pixels[at * f.fw + x];
                p[x * 4] = v >> 16; p[x * 4 + 1] = v >> 8; p[x * 4 + 2] = v; p[x * 4 + 3] = v >> 24;
            }
        }
        row(arg, y, line);
    }
    if (d) image_free(d->planes);
    image_free(d);
    image_free(alpha);
    image_free(pixels);
    image_free(line);
    return wrong;
}
