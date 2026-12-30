/* PNG, JPEG and GIF pictures; webp.c and svg.c have the others. The data comes from strangers: every length and index that
 * is read from it is checked before use. tests/host/image.sh tries damaged ones. */
#include <string.h>
#include "lib/uzlib/uzlib.h"
#include "image.h"

#define MAX_SIDE 16384
#define MAX_PIXELS (16 << 20)
static const char damaged[] = "damaged", too_large[] = "too large", unknown[] = "of an unknown kind", no_memory[] = "too large for the memory";

static uint32_t be16(const uint8_t *p) { return p[0] << 8 | p[1]; }
static uint32_t be32(const uint8_t *p) { return (uint32_t)p[0] << 24 | p[1] << 16 | p[2] << 8 | p[3]; }

/* ---- scaling: takes the rows from top to bottom ---- */
struct scaler {
    int sw, sh, w, h, row;                      /* row: the one being added up */
    uint32_t *sums, *counts;                    /* of the pixels that become one */
    uint32_t *map;                              /* smaller: where each pixel goes; larger: where each comes from */
    uint8_t *to;
    uint32_t background;
};

static bool scaler_open(struct scaler *s, int sw, int sh, int w, int h, uint32_t background, uint8_t *to) {
    *s = (struct scaler){ .sw = sw, .sh = sh, .w = w, .h = h, .to = to, .background = background };
    int n = w > sw ? w : sw;
    s->sums = image_alloc((w * 4 + n) * sizeof *s->sums);
    if (!s->sums) return false;
    s->counts = s->sums + w * 3;
    s->map = s->counts + w;
    for (int i = 0; i < n; i++) s->map[i] = w > sw ? (int64_t)i * sw / w : (int64_t)i * w / sw;
    return true;
}

static void scaler_flush(struct scaler *s, int row) {
    uint8_t *p = s->to + (size_t)row * s->w * 3;
    for (int x = 0; x < s->w; x++) {
        const uint32_t n = s->counts[x], *sum = s->sums + x * 3;
        if (n < 2) { *p++ = sum[0]; *p++ = sum[1]; *p++ = sum[2]; }
        else { *p++ = sum[0] / n; *p++ = sum[1] / n; *p++ = sum[2] / n; }
    }
}

/* pixels: red, green, blue and, with alpha, how solid it is */
static void scaler_row(struct scaler *s, int y, const uint8_t *pixels, bool alpha) {
    if (y < 0 || y >= s->sh) return;
    if (!alpha && s->w == s->sw && s->h == s->sh) { memcpy(s->to + (size_t)y * s->w * 3, pixels, s->w * 3); return; }
    int first = (int64_t)y * s->h / s->sh, last = (int64_t)(y + 1) * s->h / s->sh;
    if (first != s->row || s->h >= s->sh) { memset(s->sums, 0, s->w * 4 * sizeof *s->sums); s->row = first; }
    int step = alpha ? 4 : 3;
    int back[3] = { s->background >> 16 & 255, s->background >> 8 & 255, s->background & 255 };
    bool larger = s->w > s->sw;
    int n = larger ? s->w : s->sw;
    for (int i = 0; i < n; i++) {
        int from = larger ? s->map[i] : i, x = larger ? i : s->map[i];
        const uint8_t *p = pixels + from * step;
        uint32_t *sum = s->sums + x * 3;
        if (!alpha || p[3] == 255) { sum[0] += p[0]; sum[1] += p[1]; sum[2] += p[2]; }
        else for (int c = 0; c < 3; c++) sum[c] += (p[c] * p[3] + back[c] * (255 - p[3])) / 255;
        s->counts[x]++;
    }
    if (s->h >= s->sh) for (int r = first; r < last; r++) scaler_flush(s, r);
    else if (last != first || y == s->sh - 1) scaler_flush(s, first);
}

/* ---- PNG ---- */
struct png {
    const uint8_t *data, *end, *next;           /* next: the chunk after the one being read */
    int w, h, depth, type, channels;
    uint8_t palette[256][4];
    int key[3];                                 /* the color that is see-through; -1: none */
};

static int png_more(void *arg) {                /* on to the next IDAT chunk */
    uzlib_uncomp_t *z = arg;
    struct png *p = (struct png *)z->dest_start;    /* not used by uzlib when there is a window */
    while (p->end - p->next >= 12) {
        uint32_t n = be32(p->next);
        const uint8_t *body = p->next + 8;
        if (memcmp(p->next + 4, "IDAT", 4) || n > (uint32_t)(p->end - body)) return -1;
        p->next = (uint32_t)(p->end - body) - n >= 4 ? body + n + 4 : p->end;
        if (!n) continue;
        z->source = body + 1;
        z->source_limit = body + n;
        return *body;
    }
    return -1;
}

static bool png_unfilter(int filter, uint8_t *row, const uint8_t *above, int n, int step) {
    for (int i = 0; i < n; i++) {
        int a = i >= step ? row[i - step] : 0, b = above[i], c = i >= step ? above[i - step] : 0;
        switch (filter) {
        case 0: return true;
        case 1: row[i] += a; break;
        case 2: row[i] += b; break;
        case 3: row[i] += (a + b) / 2; break;
        case 4: {
            int pa = b - c, pb = a - c, pc = pa + pb;
            pa = pa < 0 ? -pa : pa; pb = pb < 0 ? -pb : pb; pc = pc < 0 ? -pc : pc;
            row[i] += pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
            break;
        }
        default: return false;
        }
    }
    return true;
}

static void png_expand(const struct png *p, const uint8_t *row, uint8_t *out, int n, int step) {    /* to 4 bytes a pixel, step apart */
    int bytes = p->depth == 16 ? 2 : 1;
    for (int x = 0; x < n; x++, out += 4 * step) {
        int v[4] = { 0 };
        for (int c = 0; c < p->channels; c++) {
            int i = x * p->channels + c;
            if (p->depth >= 8) v[c] = bytes == 2 ? (int)be16(row + i * 2) : row[i];
            else v[c] = row[i * p->depth / 8] >> (8 - p->depth - i * p->depth % 8) & ((1 << p->depth) - 1);
        }
        if (p->type == 3) { memcpy(out, p->palette[v[0]], 4); continue; }
        bool see_through = p->key[0] == v[0] && (p->channels < 3 || (p->key[1] == v[1] && p->key[2] == v[2]));
        for (int c = 0; c < p->channels; c++) v[c] = bytes == 2 ? v[c] >> 8 : p->depth < 8 ? v[c] * 255 / ((1 << p->depth) - 1) : v[c];
        if (p->channels < 3) { out[0] = out[1] = out[2] = v[0]; out[3] = p->channels == 2 ? v[1] : 255; }
        else { out[0] = v[0]; out[1] = v[1]; out[2] = v[2]; out[3] = p->channels == 4 ? v[3] : 255; }
        if (see_through) out[3] = 0;
    }
}

static const char *png_decode(const uint8_t *data, size_t size, int w, int h, uint32_t background, uint8_t *to) {
    struct png p = { .data = data, .end = data + size, .key = { -1, -1, -1 } };
    int sw, sh;
    if (!image_size(data, size, &sw, &sh) || size < 33) return damaged;
    p.w = sw;
    p.h = sh;
    p.depth = data[24];
    p.type = data[25];
    int interlace = data[28];
    static const uint8_t channels[] = { 1, 0, 3, 1, 2, 0, 4 };
    if (p.type > 6 || !(p.channels = channels[p.type]) || interlace > 1 || data[26] || data[27]) return damaged;
    int d = p.depth;
    if (d != 8 && !(d == 16 && p.type != 3) && !((d == 1 || d == 2 || d == 4) && (p.type == 0 || p.type == 3))) return damaged;
    for (int i = 0; i < 256; i++) p.palette[i][3] = 255;

    p.next = data + 33;                         /* after IHDR */
    for (;;) {
        if (p.end - p.next < 12) return damaged;
        uint32_t n = be32(p.next);
        const uint8_t *body = p.next + 8;
        if (!memcmp(p.next + 4, "IDAT", 4)) break;
        if (n > (uint32_t)(p.end - body) - 4) return damaged;
        if (!memcmp(p.next + 4, "PLTE", 4)) for (uint32_t i = 0; i < n / 3 && i < 256; i++) memcpy(p.palette[i], body + i * 3, 3);
        if (!memcmp(p.next + 4, "tRNS", 4)) {
            if (p.type == 3) for (uint32_t i = 0; i < n && i < 256; i++) p.palette[i][3] = body[i];
            else if (p.type == 0 && n >= 2) p.key[0] = be16(body);
            else if (p.type == 2 && n >= 6) for (int i = 0; i < 3; i++) p.key[i] = be16(body + 2 * i);
        }
        p.next = body + n + 4;
    }

    int bits = p.depth * p.channels, step = (bits + 7) / 8;
    size_t line = ((size_t)p.w * bits + 7) / 8;
    struct scaler s = { 0 };
    uzlib_uncomp_t *z = image_alloc(sizeof *z);
    uint8_t *window = image_alloc(32768), *rows = image_alloc((line + 1) * 2), *pixels = image_alloc((size_t)p.w * 4 * (interlace ? p.h : 1));
    const char *wrong = no_memory;
    int wbits;
    if (!z || !window || !rows || !pixels || !scaler_open(&s, p.w, p.h, w, h, background, to)) goto done;
    wrong = damaged;
    uzlib_uncompress_init(z, window, 32768);
    z->dest_start = (unsigned char *)&p;
    z->source_read_cb = png_more;
    z->source_read_data = z;
    if (uzlib_parse_zlib_gzip_header(z, &wbits) != UZLIB_HEADER_ZLIB) goto done;
    static const uint8_t x0[] = { 0, 4, 0, 2, 0, 1, 0 }, y0[] = { 0, 0, 4, 0, 2, 0, 1 }, dx[] = { 8, 8, 4, 4, 2, 2, 1 }, dy[] = { 8, 8, 8, 4, 4, 2, 2 };
    for (int pass = 0; pass < (interlace ? 7 : 1); pass++) {
        int px = interlace ? x0[pass] : 0, py = interlace ? y0[pass] : 0, sx = interlace ? dx[pass] : 1, sy = interlace ? dy[pass] : 1;
        int pw = (p.w - px + sx - 1) / sx;
        if (pw <= 0 || p.w <= px) continue;
        size_t n = ((size_t)pw * bits + 7) / 8;
        uint8_t *now = rows, *above = rows + line + 1;
        memset(rows, 0, (line + 1) * 2);
        for (int y = py; y < p.h; y += sy) {
            z->dest = now;
            z->dest_limit = now + n + 1;
            int r = uzlib_uncompress(z);
            if (r < 0 || z->dest != z->dest_limit || !png_unfilter(now[0], now + 1, above + 1, n, step)) goto done;
            if (interlace) png_expand(&p, now + 1, pixels + ((size_t)y * p.w + px) * 4, pw, sx);
            else { png_expand(&p, now + 1, pixels, pw, 1); scaler_row(&s, y, pixels, true); }
            uint8_t *t = now; now = above; above = t;
        }
    }
    if (interlace) for (int y = 0; y < p.h; y++) scaler_row(&s, y, pixels + (size_t)y * p.w * 4, true);
    wrong = NULL;
done:
    image_free(s.sums);
    image_free(pixels);
    image_free(rows);
    image_free(window);
    image_free(z);
    return wrong;
}

/* ---- GIF: the first picture ---- */
static const char *gif_decode(const uint8_t *data, size_t size, int w, int h, uint32_t background, uint8_t *to) {
    const uint8_t *p = data + 13, *end = data + size, *colors = NULL;
    int sw = data[6] | data[7] << 8, sh = data[8] | data[9] << 8, color_count = 0, clear = -1;
    if (size < 13) return damaged;
    if (data[10] & 0x80) {
        color_count = 2 << (data[10] & 7);
        if (end - p < color_count * 3) return damaged;
        colors = p;
        p += color_count * 3;
    }
    for (;;) {                                  /* what comes before the picture */
        if (p >= end) return damaged;
        if (*p == 0x2C) break;
        if (*p != 0x21 || end - p < 3) return damaged;
        if (p[1] == 0xF9 && end - p >= 8 && p[2] == 4 && p[3] & 1) clear = p[6];
        for (p += 2; p < end && *p; p += *p + 1) { if (end - p <= *p) return damaged; }
        p++;
    }
    if (end - p < 11) return damaged;
    int x0 = p[1] | p[2] << 8, y0 = p[3] | p[4] << 8, pw = p[5] | p[6] << 8, ph = p[7] | p[8] << 8, flags = p[9];
    p += 10;
    if (flags & 0x80) {
        color_count = 2 << (flags & 7);
        if (end - p < color_count * 3) return damaged;
        colors = p;
        p += color_count * 3;
    }
    if (end - p < 2 || !colors || !pw || !ph || pw > MAX_SIDE || ph > MAX_SIDE || pw * ph > MAX_PIXELS) return damaged;
    int least = *p++;
    if (least < 1 || least > 8) return damaged;

    struct codes { uint16_t before[4096]; uint8_t last[4096], out[4097]; } *t = image_alloc(sizeof *t);
    uint8_t *pixels = image_alloc((size_t)pw * ph), *row = image_alloc((size_t)sw * 4);
    struct scaler s = { 0 };
    const char *wrong = no_memory;
    if (!t || !pixels || !row || !scaler_open(&s, sw, sh, w, h, background, to)) goto done;
    int stop = 1 << least, count = stop + 2, bits = least + 1, old = -1, first = 0;
    uint32_t have = 0, buffer = 0;
    size_t at = 0, total = (size_t)pw * ph, block = 0;
    for (int i = 0; i < stop; i++) t->last[i] = i;
    while (at < total) {
        while ((int)have < bits) {
            if (!block) { if (p >= end || !(block = *p++)) goto drawn; }
            if (p >= end) goto drawn;
            buffer |= (uint32_t)*p++ << have;
            have += 8;
            block--;
        }
        int code = buffer & ((1 << bits) - 1), n = 0;
        buffer >>= bits;
        have -= bits;
        if (code == stop) { count = stop + 2; bits = least + 1; old = -1; continue; }
        if (code == stop + 1) break;
        if (code > count || (code == count && old < 0) || (old < 0 && code > stop)) break;
        int c = code == count ? old : code;
        if (code == count) t->out[n++] = first;
        while (c >= stop + 2 && n < 4096) { t->out[n++] = t->last[c]; c = t->before[c]; }
        if (c >= stop) break;
        first = c;
        t->out[n++] = c;
        while (n && at < total) pixels[at++] = t->out[--n];
        if (old >= 0 && count < 4096) {
            t->before[count] = old;
            t->last[count++] = first;
            if (count == 1 << bits && bits < 12) bits++;
        }
        old = code;
    }
drawn:
    if (at < total) memset(pixels + at, clear >= 0 ? clear : 0, total - at);
    for (int y = 0; y < sh; y++) {
        memset(row, 0, (size_t)sw * 4);
        int r = y - y0;
        if (r >= 0 && r < ph) {
            if (flags & 0x40) {                 /* every eighth row first, and so on */
                int a = (ph + 7) / 8, b = a + (ph + 3) / 8, d = b + (ph + 1) / 4;
                r = r % 8 == 0 ? r / 8 : r % 8 == 4 ? a + r / 8 : r % 4 == 2 ? b + r / 4 : d + r / 2;
            }
            for (int x = 0; x < pw && x0 + x < sw && r < ph; x++) {
                int c = pixels[(size_t)r * pw + x];
                if (c == clear || c >= color_count) continue;
                memcpy(row + (x0 + x) * 4, colors + c * 3, 3);
                row[(x0 + x) * 4 + 3] = 255;
            }
        }
        scaler_row(&s, y, row, true);
    }
    wrong = NULL;
done:
    image_free(s.sums);
    image_free(row);
    image_free(pixels);
    image_free(t);
    return wrong;
}

/* ---- JPEG ---- */
struct huffman { uint16_t quick[512]; uint8_t values[256]; int32_t limit[18]; int shift[17]; bool there; };   /* quick: length << 8 | value */
struct component { int id, hs, vs, table, dc, ac, last, bw, bh; int16_t *coefficients; uint8_t *plane; };
struct jpeg {
    const uint8_t *p, *end;
    int w, h, count, hmax, vmax, mw, mh;        /* mw, mh: in MCUs */
    bool progressive, adobe_rgb;
    int restart;
    uint16_t quant[4][64];
    struct huffman huffman[2][4];
    struct component c[3];
    uint32_t bits;
    int have;
    int run;                                    /* blocks without more coefficients */
    int n, ow, oh;                              /* blocks become n x n pixels, the picture ow x oh: 8, or less for a small copy */
};
static const uint8_t zigzag[64] = {
    0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63 };

static void fill(struct jpeg *j) {              /* zeros after the end of the data */
    while (j->have <= 24) {
        uint32_t b = 0;
        if (j->p < j->end) {
            b = *j->p;
            if (b != 0xFF) j->p++;
            else if (j->end - j->p >= 2 && j->p[1] == 0) j->p += 2;
            else b = 0;                         /* a marker: stay there */
        }
        j->bits |= b << (24 - j->have);
        j->have += 8;
    }
}

static int take(struct jpeg *j, int n) {
    if (!n) return 0;
    if (j->have < n) fill(j);
    int v = j->bits >> (32 - n);
    j->bits <<= n;
    j->have -= n;
    return v;
}

static int take_signed(struct jpeg *j, int n) {
    int v = take(j, n);
    return n && v < 1 << (n - 1) ? v - (1 << n) + 1 : v;
}

static int symbol(struct jpeg *j, const struct huffman *t) {    /* -1: there is no such code */
    if (j->have < 16) fill(j);
    int q = t->quick[j->bits >> 23];
    if (q) { j->bits <<= q >> 8; j->have -= q >> 8; return q & 255; }
    int32_t v = j->bits >> 16;
    for (int n = 10; n <= 16; n++) {
        if (v >= t->limit[n]) continue;
        int i = (v >> (16 - n)) + t->shift[n];
        j->bits <<= n;
        j->have -= n;
        return i >= 0 && i < 256 ? t->values[i] : -1;
    }
    return -1;
}

static bool read_huffman(struct jpeg *j, const uint8_t *p, int n) {
    while (n >= 17) {
        int kind = p[0] >> 4, id = p[0] & 15, total = 0;
        if (kind > 1 || id > 3) return false;
        for (int i = 1; i <= 16; i++) total += p[i];
        if (total > 256 || n < 17 + total) return false;
        struct huffman *t = &j->huffman[kind][id];
        memset(t, 0, sizeof *t);
        memcpy(t->values, p + 17, total);
        int code = 0, k = 0;
        for (int len = 1; len <= 16; len++) {
            t->shift[len] = k - code;
            for (int i = 0; i < p[len]; i++, code++, k++) {
                if (code >= 1 << len) return false;
                if (len <= 9) for (int r = 0; r < 1 << (9 - len); r++) t->quick[code << (9 - len) | r] = len << 8 | t->values[k];
            }
            t->limit[len] = code << (16 - len);
            code <<= 1;
        }
        t->there = true;
        p += 17 + total;
        n -= 17 + total;
    }
    return n == 0;
}

/* One 8 x 8 block, from coefficients to pixels; the usual integer method. */
static uint8_t clamp(int v) { return v < 0 ? 0 : v > 255 ? 255 : v; }
static void idct_1d(const int *in, int step, int *o) {
    int z2 = in[2 * step], z3 = in[6 * step], z1 = (z2 + z3) * 4433, t2 = z1 - z3 * 15137, t3 = z1 + z2 * 6270;
    int t0 = (in[0] + in[4 * step]) * 8192, t1 = (in[0] - in[4 * step]) * 8192;
    int e0 = t0 + t3, e3 = t0 - t3, e1 = t1 + t2, e2 = t1 - t2;
    int a = in[7 * step], b = in[5 * step], c = in[3 * step], d = in[step];
    int s1 = a + d, s2 = b + c, s3 = a + c, s4 = b + d, s5 = (s3 + s4) * 9633;
    a *= 2446; b *= 16819; c *= 25172; d *= 12299;
    s1 *= -7373; s2 *= -20995; s3 = s3 * -16069 + s5; s4 = s4 * -3196 + s5;
    a += s1 + s3; b += s2 + s4; c += s2 + s3; d += s1 + s4;
    o[0] = e0 + d; o[7] = e0 - d; o[1] = e1 + c; o[6] = e1 - c; o[2] = e2 + b; o[5] = e2 - b; o[3] = e3 + a; o[4] = e3 - a;
}

static void idct(const int16_t *in, const uint16_t *quant, uint8_t *to, int stride) {
    int v[64], o[8], any = 0;
    for (int i = 1; i < 64; i++) any |= in[i];
    if (!any) {                                 /* one color; there are many of these */
        int all = clamp(((in[0] * quant[0] + 4) >> 3) + 128);
        for (int y = 0; y < 8; y++) memset(to + y * stride, all, 8);
        return;
    }
    for (int i = 0; i < 64; i++) v[i] = in[i] * quant[i];
    for (int x = 0; x < 8; x++) {
        if (!(v[x + 8] | v[x + 16] | v[x + 24] | v[x + 32] | v[x + 40] | v[x + 48] | v[x + 56])) {
            for (int y = 7; y >= 0; y--) v[y * 8 + x] = v[x] * 4;
            continue;
        }
        idct_1d(v + x, 8, o);
        for (int y = 0; y < 8; y++) v[y * 8 + x] = (o[y] + 1024) >> 11;
    }
    for (int y = 0; y < 8; y++) {
        idct_1d(v + y * 8, 1, o);
        for (int x = 0; x < 8; x++) to[y * stride + x] = clamp(((o[x] + (1 << 17)) >> 18) + 128);
    }
}

/* The same with fewer pixels, for a picture that is shown at half the size, a quarter or an eighth. */
static void idct_small(const int16_t *in, const uint16_t *quant, uint8_t *to, int stride, int n) {
    static const int16_t four[4][4] = { { 2048, 2676, 2048, 1108 }, { 2048, 1108, -2048, -2676 }, { 2048, -1108, -2048, 2676 }, { 2048, -2676, 2048, -1108 } };
    static const int16_t two[2][4] = { { 2048, 2048 }, { 2048, -2048 } };
    if (n == 1) { *to = clamp(((in[0] * quant[0] + 4) >> 3) + 128); return; }
    const int16_t (*m)[4] = n == 4 ? four : two;
    int v[16];                                  /* 2048 times cos(...), times the square root of 2 but for the first */
    for (int x = 0; x < n; x++)
        for (int y = 0; y < n; y++) {
            int sum = 0;
            for (int k = 0; k < n; k++) sum += m[y][k] * (in[k * 8 + x] * quant[k * 8 + x]);
            v[y * n + x] = (sum + 64) >> 7;
        }
    for (int y = 0; y < n; y++)
        for (int x = 0; x < n; x++) {
            int sum = 0;
            for (int k = 0; k < n; k++) sum += m[x][k] * v[y * n + k];
            to[y * stride + x] = clamp(((sum + (1 << 17)) >> 18) + 128);
        }
}

static void block_pixels(const struct jpeg *j, const struct component *c, const int16_t *in, uint8_t *to) {
    if (j->n == 8) idct(in, j->quant[c->table], to, c->bw * 8);
    else idct_small(in, j->quant[c->table], to, c->bw * j->n, j->n);
}

/* A block of a picture that is stored in one go. */
static bool block_whole(struct jpeg *j, struct component *c, int16_t *b) {
    const struct huffman *dc = &j->huffman[0][c->dc], *ac = &j->huffman[1][c->ac];
    int n = symbol(j, dc);
    if (n < 0 || n > 15) return false;
    b[0] = c->last += take_signed(j, n);
    for (int k = 1; k < 64; k++) {
        int s = symbol(j, ac);
        if (s < 0) return false;
        if (!(s & 15)) { if (s != 0xF0) break; k += 15; continue; }
        k += s >> 4;
        if (k > 63) return false;
        b[zigzag[k]] = take_signed(j, s & 15);
    }
    return true;
}

/* A block's share of one scan of a progressive picture: coefficients first..last, down to bit low. */
static bool block_part(struct jpeg *j, struct component *c, int16_t *b, int first, int last, int high, int low) {
    if (!first) {
        if (high) { if (take(j, 1)) b[0] |= 1 << low; return true; }
        int n = symbol(j, &j->huffman[0][c->dc]);
        if (n < 0 || n > 15) return false;
        b[0] = (c->last += take_signed(j, n)) * (1 << low);
        return true;
    }
    const struct huffman *t = &j->huffman[1][c->ac];
    if (!high) {
        if (j->run) { j->run--; return true; }
        for (int k = first; k <= last; k++) {
            int s = symbol(j, t);
            if (s < 0) return false;
            int skip = s >> 4, n = s & 15;
            if (!n) {
                if (skip < 15) { j->run = (1 << skip) - 1 + take(j, skip); break; }
                k += 15;
                continue;
            }
            k += skip;
            if (k > 63) return false;
            b[zigzag[k]] = take_signed(j, n) * (1 << low);
        }
        return true;
    }
    int bit = 1 << low, k = first;
    if (!j->run) {
        for (; k <= last; k++) {
            int s = symbol(j, t);
            if (s < 0) return false;
            int skip = s >> 4, v = 0;
            if (s & 15) v = take(j, 1) ? bit : -bit;
            else if (skip < 15) { j->run = (1 << skip) + take(j, skip); break; }
            for (; k <= last; k++) {
                int16_t *q = &b[zigzag[k]];
                if (*q) { if (take(j, 1) && !(*q & bit)) *q += *q > 0 ? bit : -bit; }
                else if (!skip--) { if (v) *q = v; break; }
            }
        }
    }
    if (j->run) {
        for (; k <= last; k++) {
            int16_t *q = &b[zigzag[k]];
            if (*q && take(j, 1) && !(*q & bit)) *q += *q > 0 ? bit : -bit;
        }
        j->run--;
    }
    return true;
}

static void restart(struct jpeg *j) {           /* go to after the next restart marker */
    j->bits = j->have = j->run = 0;
    for (int i = 0; i < j->count; i++) j->c[i].last = 0;
    while (j->end - j->p >= 2 && !(j->p[0] == 0xFF && j->p[1] != 0 && j->p[1] != 0xFF)) j->p++;
    if (j->end - j->p >= 2 && j->p[1] >= 0xD0 && j->p[1] <= 0xD7) j->p += 2;
}

/* Turns a row of MCUs, now in the planes, into rows of pixels. */
static void jpeg_rows(struct jpeg *j, struct scaler *s, int my, uint8_t *row) {
    int n = j->n, shift[3] = { 0 };             /* the usual proportions are 1 and 2 */
    bool usual = true;
    for (int i = 0; i < j->count; i++) {
        if (j->hmax == j->c[i].hs * 2) shift[i] = 1;
        else if (j->hmax != j->c[i].hs) usual = false;
    }
    for (int y = 0; y < n * j->vmax; y++) {
        int line = my * n * j->vmax + y;
        if (line >= j->oh) return;
        const uint8_t *from[3];
        for (int i = 0; i < j->count; i++) from[i] = j->c[i].plane + (size_t)(y * j->c[i].vs / j->vmax) * j->c[i].bw * n;
        uint8_t *o = row;
        for (int x = 0; x < j->ow; x++, o += 3) {
            int a = from[0][usual ? x >> shift[0] : x * j->c[0].hs / j->hmax];
            if (j->count == 1) { o[0] = o[1] = o[2] = a; continue; }
            int b = from[1][usual ? x >> shift[1] : x * j->c[1].hs / j->hmax], r = from[2][usual ? x >> shift[2] : x * j->c[2].hs / j->hmax];
            if (j->adobe_rgb) { o[0] = a; o[1] = b; o[2] = r; continue; }
            b -= 128; r -= 128;
            o[0] = clamp(a + ((91881 * r + 32768) >> 16));
            o[1] = clamp(a - ((22554 * b + 46802 * r + 32768) >> 16));
            o[2] = clamp(a + ((116130 * b + 32768) >> 16));
        }
        scaler_row(s, line, row, false);
    }
}

static const char *jpeg_scan(struct jpeg *j, const uint8_t *p, int n, struct scaler *s, uint8_t *row) {
    int count = n > 0 ? p[0] : 0, used[3];
    if (count < 1 || count > j->count || n < 4 + 2 * count) return damaged;
    for (int i = 0; i < count; i++) {
        used[i] = -1;
        for (int k = 0; k < j->count; k++) if (j->c[k].id == p[1 + 2 * i]) used[i] = k;
        for (int k = 0; k < i; k++) if (used[k] == used[i]) return damaged;
        if (used[i] < 0) return damaged;
        struct component *c = &j->c[used[i]];
        c->dc = p[2 + 2 * i] >> 4;
        c->ac = p[2 + 2 * i] & 15;
        if (c->dc > 3 || c->ac > 3) return damaged;
    }
    int first = p[1 + 2 * count], last = p[2 + 2 * count], high = p[3 + 2 * count] >> 4, low = p[3 + 2 * count] & 15;
    if (j->progressive && (first > last || last > 63 || low > 13 || (first && count > 1) || (!first && last))) return damaged;
    for (int i = 0; i < count; i++) {
        const struct component *c = &j->c[used[i]];
        if ((!j->progressive || !first) && !(j->progressive && high) && !j->huffman[0][c->dc].there) return damaged;
        if ((!j->progressive || first) && !j->huffman[1][c->ac].there) return damaged;
    }
    if (!j->progressive && count != j->count) return unknown;   /* the colors one after the other: rare */
    j->p = p + n;
    j->bits = j->have = j->run = 0;
    for (int i = 0; i < j->count; i++) j->c[i].last = 0;

    /* A scan of one component has only the blocks that hold something of the picture. */
    bool alone = count == 1;
    struct component *c0 = &j->c[used[0]];
    int across = alone && j->progressive ? (j->w * c0->hs + 8 * j->hmax - 1) / (8 * j->hmax) : j->mw;
    int down = alone && j->progressive ? (j->h * c0->vs + 8 * j->vmax - 1) / (8 * j->vmax) : j->mh;
    int left = j->restart;
    bool ok = true;
    for (int y = 0; y < down; y++) {
        for (int x = 0; x < across; x++) {
            if (j->restart && !left) { restart(j); left = j->restart; ok = true; }
            left--;
            for (int i = 0; i < count; i++) {
                struct component *c = &j->c[used[i]];
                int hs = alone && j->progressive ? 1 : c->hs, vs = alone && j->progressive ? 1 : c->vs;
                for (int b = 0; b < hs * vs; b++) {
                    int bx = x * hs + b % hs, by = y * vs + b / hs;
                    if (j->progressive) {
                        if (ok) ok = block_part(j, c, c->coefficients + ((size_t)by * c->bw + bx) * 64, first, last, high, low);
                        continue;
                    }
                    int16_t values[64] = { 0 };
                    if (ok) ok = block_whole(j, c, values);
                    if (!ok) { memset(values, 0, sizeof values); values[0] = c->last; }
                    block_pixels(j, c, values, c->plane + ((size_t)(by - y * vs) * j->n * c->bw + bx) * j->n);
                }
            }
        }
        if (!j->progressive) jpeg_rows(j, s, y, row);
    }
    return NULL;
}

static const char *jpeg_frame(struct jpeg *j, const uint8_t *p, int n) {
    if (j->count || n < 6 || p[0] != 8) return j->count ? damaged : unknown;
    j->h = be16(p + 1);
    j->w = be16(p + 3);
    int count = p[5];
    if (count != 1 && count != 3) return unknown;
    if (n < 6 + 3 * count || !j->w || !j->h) return damaged;
    j->hmax = j->vmax = 1;
    for (int i = 0; i < count; i++) {
        struct component *c = &j->c[i];
        c->id = p[6 + 3 * i];
        c->hs = p[7 + 3 * i] >> 4;
        c->vs = p[7 + 3 * i] & 15;
        c->table = p[8 + 3 * i];
        if (c->hs < 1 || c->hs > 4 || c->vs < 1 || c->vs > 4 || c->table > 3) return damaged;
        if (count == 1) c->hs = c->vs = 1;
        if (c->hs > j->hmax) j->hmax = c->hs;
        if (c->vs > j->vmax) j->vmax = c->vs;
    }
    j->mw = (j->w + 8 * j->hmax - 1) / (8 * j->hmax);
    j->mh = (j->h + 8 * j->vmax - 1) / (8 * j->vmax);
    for (int i = 0; i < count; i++) {
        struct component *c = &j->c[i];
        c->bw = j->mw * c->hs;
        c->bh = j->mh * c->vs;
        if (!(c->plane = image_alloc((size_t)c->bw * 8 * c->vs * 8))) return no_memory;
        if (j->progressive && !(c->coefficients = image_alloc((size_t)c->bw * c->bh * 128))) return no_memory;
    }
    j->count = count;
    return NULL;
}

static const char *jpeg_decode(const uint8_t *data, size_t size, int w, int h, uint32_t background, uint8_t *to) {
    struct jpeg *j = image_alloc(sizeof *j);
    struct scaler s = { 0 };
    uint8_t *row = NULL;
    const char *wrong = NULL;
    int scans = 0;
    if (!j) return no_memory;
    j->p = data + 2;
    j->end = data + size;
    while (!wrong) {
        while (j->end - j->p >= 2 && !(j->p[0] == 0xFF && j->p[1] != 0 && j->p[1] != 0xFF && !(j->p[1] >= 0xD0 && j->p[1] <= 0xD7))) j->p++;
        if (j->end - j->p < 4 || j->p[1] == 0xD9) break;
        int marker = j->p[1], n = be16(j->p + 2) - 2;
        const uint8_t *p = j->p + 4;
        if (n < 0 || n > j->end - p) { wrong = damaged; break; }
        j->p = p + n;
        switch (marker) {
        case 0xC0: case 0xC1: case 0xC2:
            j->progressive = marker == 0xC2;
            wrong = jpeg_frame(j, p, n);
            for (j->n = 8; j->n > 1 && j->w / (16 / j->n) >= w && j->h / (16 / j->n) >= h;) j->n /= 2;
            j->ow = (j->w * j->n + 7) / 8;
            j->oh = (j->h * j->n + 7) / 8;
            if (!wrong && (!(row = image_alloc((size_t)j->ow * 3)) || !scaler_open(&s, j->ow, j->oh, w, h, background, to))) wrong = no_memory;
            break;
        case 0xC3: case 0xC5: case 0xC6: case 0xC7: case 0xC9: case 0xCA: case 0xCB: case 0xCD: case 0xCE: case 0xCF: wrong = unknown; break;
        case 0xC4: if (!read_huffman(j, p, n)) wrong = damaged; break;
        case 0xDB:
            while (n > 0 && !wrong) {
                int wide = p[0] >> 4, id = p[0] & 15, bytes = 64 * (wide + 1);
                if (wide > 1 || id > 3 || n < 1 + bytes) { wrong = damaged; break; }
                for (int i = 0; i < 64; i++) j->quant[id][zigzag[i]] = wide ? be16(p + 1 + 2 * i) : p[1 + i];
                p += 1 + bytes;
                n -= 1 + bytes;
            }
            break;
        case 0xDD: if (n >= 2) j->restart = be16(p); break;
        case 0xEE: if (n >= 12 && !memcmp(p, "Adobe", 5)) j->adobe_rgb = p[11] == 0; break;
        case 0xDA:
            if (!j->count || ++scans > 100) { wrong = damaged; break; }
            wrong = jpeg_scan(j, p, n, &s, row);
            if (!j->progressive) goto done;
        }
    }
    if (!wrong && !scans) wrong = damaged;
    if (!wrong) for (int my = 0; my < j->mh; my++) {
        for (int i = 0; i < j->count; i++) {
            struct component *c = &j->c[i];
            for (int by = 0; by < c->vs; by++) for (int bx = 0; bx < c->bw; bx++)
                block_pixels(j, c, c->coefficients + ((size_t)(my * c->vs + by) * c->bw + bx) * 64, c->plane + ((size_t)by * j->n * c->bw + bx) * j->n);
        }
        jpeg_rows(j, &s, my, row);
    }
done:
    for (int i = 0; i < 3; i++) { image_free(j->c[i].plane); image_free(j->c[i].coefficients); }
    image_free(row);
    image_free(s.sums);
    image_free(j);
    return wrong;
}

/* ---- WebP ---- */
static void webp_row(void *arg, int y, const uint8_t *pixels) { scaler_row(arg, y, pixels, true); }
static const char *webp_scaled(const uint8_t *data, size_t size, int w, int h, uint32_t background, uint8_t *to) {
    struct scaler s = { 0 };
    int sw, sh;
    if (!webp_size(data, size, &sw, &sh)) return unknown;
    if (!scaler_open(&s, sw, sh, w, h, background, to)) return no_memory;
    const char *wrong = webp_decode(data, size, webp_row, &s);
    image_free(s.sums);
    return wrong;
}

/* ---- all of them ---- */
const char *image_size(const uint8_t *data, size_t size, int *w, int *h) {
    const char *kind = NULL;
    bool loose;
    if (size >= 33 && !memcmp(data, "\x89PNG\r\n\x1a\n\0\0\0\rIHDR", 16)) {
        uint32_t a = be32(data + 16), b = be32(data + 20);
        *w = a > MAX_SIDE ? MAX_SIDE + 1 : a;
        *h = b > MAX_SIDE ? MAX_SIDE + 1 : b;
        kind = "png";
    } else if (size >= 13 && (!memcmp(data, "GIF87a", 6) || !memcmp(data, "GIF89a", 6))) {
        *w = data[6] | data[7] << 8;
        *h = data[8] | data[9] << 8;
        kind = "gif";
    } else if (size >= 4 && data[0] == 0xFF && data[1] == 0xD8) {
        for (size_t at = 2; size - at >= 9;) {
            if (data[at] != 0xFF || data[at + 1] == 0xFF || data[at + 1] == 0) { at++; continue; }
            int m = data[at + 1];
            if (m >= 0xC0 && m <= 0xCF && m != 0xC4 && m != 0xC8 && m != 0xCC) {
                *h = be16(data + at + 5);
                *w = be16(data + at + 7);
                kind = "jpeg";
                break;
            }
            size_t n = be16(data + at + 2) + 2;
            if (n > size - at) break;
            at += n;
        }
    }
    if (!kind && webp_size(data, size, w, h)) kind = "webp";
    if (!kind && size >= 11 && (data[0] == '<' || data[0] == ' ' || data[0] == '\n' || data[0] == '\r' || data[0] == '\t' || data[0] == 0xEF) && svg_size(data, size, w, h, &loose)) return loose ? "svg shape" : "svg";
    if (!kind || *w < 1 || *h < 1 || *w > MAX_SIDE || *h > MAX_SIDE || *w * *h > MAX_PIXELS) return NULL;
    return kind;
}

const char *image_decode(const uint8_t *data, size_t size, int w, int h, uint32_t background, uint8_t *to) {
    int sw, sh;
    const char *kind = image_size(data, size, &sw, &sh);
    if (!kind) return unknown;
    if (w < 1 || h < 1 || w > 4096 || h > 4096) return too_large;
    if (kind[0] == 's') return svg_decode(data, size, w, h, background, 0, 0, to);
    return (kind[0] == 'p' ? png_decode : kind[0] == 'g' ? gif_decode : kind[0] == 'w' ? webp_scaled : jpeg_decode)(data, size, w, h, background, to);
}
