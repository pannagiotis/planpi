/* Draws SVG pictures: paths, simple shapes, fills and strokes in one color each. The data
 * comes from strangers: everything has a limit, and nothing outside of the data is asked for. */
#include <string.h>
#include "image.h"
#include "web.h"

enum { MAX_POINTS = 60000, MAX_USES = 200, MAX_NEST = 24, MAX_SIDE = 2000, MAX_SHAPES = 4000, MAX_PAINTED = 40 << 20 };

struct matrix { float a, b, c, d, e, f; };
struct point { float x, y; };
struct paint {                                  /* what elements inside have, too */
    uint32_t fill, stroke, color;               /* opacity in the highest byte; 0: none */
    float width, opacity, fill_opacity, stroke_opacity;
    bool even_odd, round;
    struct matrix m;
};
struct svg {
    const char *data, *end;
    int w, h, uses, shapes, work, painted;
    float *sums;
    int y0, y1;                                 /* the rows of sums that have been used */
    struct point *points;
    int *starts;                                /* where each piece of a path begins */
    bool *closed;
    int count, pieces;
    uint8_t *to;
};

static bool space(char c) { return c == ' ' || c == '\n' || c == '\t' || c == '\r' || c == ','; }
static bool digit(char c) { return c >= '0' && c <= '9'; }
static float bounded(float v) { return v != v ? 0 : v > 1e6f ? 1e6f : v < -1e6f ? -1e6f : v; }
static float root(float v) {                    /* the square root */
    if (!(v > 0)) return 0;
    asm("sqrtss %1, %0" : "=x"(v) : "x"(v));
    return v;
}
static void sine(float a, float *s, float *c) { /* a in radians */
    const float pi = 3.14159265f;
    a = bounded(a);
    a -= 2 * pi * (int)(a / (2 * pi));
    if (a > pi) a -= 2 * pi;
    if (a < -pi) a += 2 * pi;
    bool flip = a > pi / 2 || a < -pi / 2;
    if (flip) a = (a > 0 ? pi : -pi) - a;
    float q = a * a;
    *s = a * (1 - q / 6 * (1 - q / 20 * (1 - q / 42 * (1 - q / 72))));
    *c = (1 - q / 2 * (1 - q / 12 * (1 - q / 30 * (1 - q / 56 * (1 - q / 90))))) * (flip ? -1 : 1);
}
static float angle(float y, float x) {          /* atan2 */
    float ax = x < 0 ? -x : x, ay = y < 0 ? -y : y, t = ax > ay ? ay / ax : ay > 0 ? ax / ay : 0;
    float q = t / (1 + root(1 + t * t)), p = q * q;     /* half of the angle, twice */
    float a = 2 * q * (1 - p * (1 / 3.0f - p * (1 / 5.0f - p * (1 / 7.0f - p * (1 / 9.0f - p / 11)))));
    if (ay > ax) a = 1.57079633f - a;
    if (x < 0) a = 3.14159265f - a;
    return y < 0 ? -a : a;
}

static bool number(const char **p, const char *end, float *out) {
    const char *q = *p;
    while (q < end && space(*q)) q++;
    bool minus = q < end && *q == '-';
    if (q < end && (*q == '-' || *q == '+')) q++;
    float v = 0, part = 1;
    bool any = false;
    for (; q < end && digit(*q); q++) { if (v < 1e8f) v = v * 10 + *q - '0'; any = true; }
    if (q < end && *q == '.') for (q++; q < end && digit(*q); q++) { part /= 10; v += (*q - '0') * part; any = true; }
    if (!any) return false;
    if (q + 1 < end && (*q == 'e' || *q == 'E') && (digit(q[1]) || ((q[1] == '-' || q[1] == '+') && q + 2 < end && digit(q[2])))) {
        bool down = q[1] == '-';
        int n = 0;
        for (q += digit(q[1]) ? 1 : 2; q < end && digit(*q); q++) if (n < 40) n = n * 10 + *q - '0';
        while (n-- > 0 && v < 1e8f) v = down ? v / 10 : v * 10;
    }
    *out = bounded(minus ? -v : v);
    *p = q;
    return true;
}
static float number_of(struct str s, float full, float otherwise) {
    const char *p = s.p;
    float v;
    if (!s.n || !number(&p, s.p + s.n, &v)) return otherwise;
    return p < s.p + s.n && *p == '%' ? v * full / 100 : v;
}

/* ---- tags ---- */
/* The value of an attribute in a tag; also from its style="". */
static struct str plain_attribute(struct str tag, const char *name) {
    int n = strlen(name);
    for (int i = 1; i + n < tag.n; i++) {
        char quote = tag.p[i];
        if (quote == '"' || quote == '\'') {        /* over a value */
            const char *e = memchr(tag.p + i + 1, quote, tag.n - i - 1);
            if (!e) break;
            i = e - tag.p;
            continue;
        }
        if (!(space(tag.p[i - 1]) || tag.p[i - 1] == '"' || tag.p[i - 1] == '\'') || memcmp(tag.p + i, name, n)) continue;
        int k = i + n;
        while (k < tag.n && space(tag.p[k])) k++;
        if (k >= tag.n || tag.p[k] != '=') continue;
        for (k++; k < tag.n && space(tag.p[k]); k++) { }
        if (k >= tag.n || (tag.p[k] != '"' && tag.p[k] != '\'')) return (struct str){ "", 0 };
        const char *e = memchr(tag.p + k + 1, tag.p[k], tag.n - k - 1);
        if (!e) break;
        return web_trim((struct str){ tag.p + k + 1, e - tag.p - k - 1 });
    }
    return (struct str){ "", 0 };
}
static struct str in_declarations(struct str s, const char *name) {
    int n = strlen(name);
    for (int i = 0; i + n < s.n; i++) {
        if (memcmp(s.p + i, name, n) || (i && !space(s.p[i - 1]) && s.p[i - 1] != ';')) continue;
        int k = i + n;
        while (k < s.n && space(s.p[k])) k++;
        if (k >= s.n || s.p[k] != ':') continue;
        int e = ++k;
        while (e < s.n && s.p[e] != ';') e++;
        return web_trim((struct str){ s.p + k, e - k });
    }
    return (struct str){ "", 0 };
}
/* From <style>: only ".name{...}", as drawing programs write it. */
static struct str of_class(struct svg *g, struct str name, const char *property) {
    const char *p = g->data;
    struct str out = { "", 0 };
    while (name.n && g->end - p > 7 && (p = memchr(p, '<', g->end - p))) {
        if (g->end - p > 7 && !memcmp(p, "<style", 6)) break;
        p++;
    }
    if (!name.n || !p || g->end - p <= 7) return out;
    const char *end = p;
    while (end < g->end && !(g->end - end > 7 && !memcmp(end, "</style", 7))) end++;
    if (end - p > 20000 || g->work > 400000) return out;
    g->work += (end - p) >> 4;
    for (; p < end; p++) {
        if (*p != '.' || end - p <= name.n + 1 || memcmp(p + 1, name.p, name.n)) continue;
        char after = p[name.n + 1];
        if (after != '{' && after != ',' && !space(after)) continue;
        const char *open = memchr(p, '{', end - p), *close = open ? memchr(open, '}', end - open) : NULL;
        if (!close) break;
        struct str v = in_declarations((struct str){ open + 1, close - open - 1 }, property);
        if (v.n) out = v;
    }
    return out;
}
static struct str attribute(struct svg *g, struct str tag, const char *name) {
    struct str style = plain_attribute(tag, "style"), v = style.n ? in_declarations(style, name) : style;
    if (v.n) return v;
    struct str class = plain_attribute(tag, "class");
    int n = 0;
    while (n < class.n && !space(class.p[n])) n++;
    v = of_class(g, (struct str){ class.p, n }, name);
    return v.n ? v : plain_attribute(tag, name);
}
static bool named(struct str tag, const char *name) {
    int n = strlen(name);
    return tag.n > n && !memcmp(tag.p + 1, name, n) && (space(tag.p[n + 1]) || tag.p[n + 1] == '>' || tag.p[n + 1] == '/');
}
/* The tag that begins at p, with < and >. */
static struct str tag_at(const char *p, const char *end) {
    char quote = 0;
    const char *q = p;
    for (; q < end; q++) {
        if (quote) { if (*q == quote) quote = 0; }
        else if (*q == '"' || *q == '\'') quote = *q;
        else if (*q == '>') return (struct str){ p, q + 1 - p };
    }
    return (struct str){ p, 0 };
}
static const char *by_id(struct svg *g, struct str id) {
    for (const char *p = g->data; id.n && g->end - p > 5 && (p = memchr(p, 'i', g->end - p - 4)); p++) {
        if (memcmp(p, "id=", 3) || p == g->data || !space(p[-1]) || g->end - p < id.n + 5 || (p[3] != '"' && p[3] != '\'') || p[4 + id.n] != p[3] || memcmp(p + 4, id.p, id.n)) continue;
        while (p > g->data && *p != '<') p--;
        return *p == '<' ? p : NULL;
    }
    return NULL;
}

/* ---- areas: how much of each pixel is inside ---- */
static void edge(struct svg *g, struct point a, struct point b) {
    float dir = 1, right = g->w;
    if (a.y == b.y) return;
    if (a.y > b.y) { struct point t = a; a = b; b = t; dir = -1; }
    if (b.y <= 0 || a.y >= g->h) return;
    float slope = (b.x - a.x) / (b.y - a.y), x = a.x;
    if (a.y < 0) { x -= a.y * slope; a.y = 0; }
    int first = (int)a.y, last = b.y >= g->h ? g->h : (int)b.y + (b.y > (int)b.y);
    if (first < g->y0) g->y0 = first;
    if (last > g->y1) g->y1 = last;
    for (int y = first; y < last; y++) {
        float *row = g->sums + (size_t)y * (g->w + 2);
        float from = y > a.y ? y : a.y, to = y + 1 < b.y ? y + 1 : b.y, dy = to - from, next = x + slope * dy, d = dy * dir;
        if (dy <= 0) continue;
        float l = x < next ? x : next, r = x < next ? next : x;
        x = next;
        l = l < 0 ? 0 : l > right ? right : l;
        r = r < 0 ? 0 : r > right ? right : r;
        int li = (int)l, ri = (int)r + (r > (int)r);
        if (ri <= li + 1) {
            float middle = (l + r) / 2 - li;
            row[li] += d * (1 - middle);
            row[li + 1] += d * middle;
        } else {
            float s = 1 / (r - l), x0 = l - li, a0 = s * (1 - x0) * (1 - x0) / 2, x1 = r - ri + 1, am = s * x1 * x1 / 2;
            row[li] += d * a0;
            if (ri == li + 2) row[li + 1] += d * (1 - a0 - am);
            else {
                float a1 = s * (1.5f - x0);
                row[li + 1] += d * (a1 - a0);
                for (int i = li + 2; i < ri - 1; i++) row[i] += d * s;
                row[ri - 1] += d * (1 - (a1 + (ri - li - 3) * s) - am);
            }
            row[ri] += d * am;
        }
    }
}
static void blend(struct svg *g, uint32_t color, float opacity, bool even_odd) {
    opacity *= (color >> 24) / 255.0f;
    int c[3] = { color >> 16 & 255, color >> 8 & 255, color & 255 };
    if (g->y1 > g->y0) g->painted += (g->y1 - g->y0) * g->w;
    for (int y = g->y0; y < g->y1; y++) {
        float *row = g->sums + (size_t)y * (g->w + 2), sum = 0;
        uint8_t *p = g->to + (size_t)y * g->w * 3;
        for (int x = 0; x < g->w; x++, p += 3) {
            sum += row[x];
            float v = sum < 0 ? -sum : sum;
            if (even_odd) { v -= 2 * (int)(v / 2); if (v > 1) v = 2 - v; }
            if (v < 0.004f) continue;
            int a = (v > 1 ? 1 : v) * opacity * 256;
            for (int i = 0; i < 3; i++) p[i] += (c[i] - p[i]) * a >> 8;
        }
        memset(row, 0, (g->w + 2) * sizeof *row);
    }
    g->y0 = g->h;
    g->y1 = 0;
}

/* ---- paths ---- */
static void begin(struct svg *g, struct point p) {
    if (g->pieces >= MAX_POINTS / 4 || g->count >= MAX_POINTS) return;
    g->starts[g->pieces] = g->count;
    g->closed[g->pieces++] = false;
    g->points[g->count++] = p;
}
static void to(struct svg *g, struct point p) { if (g->pieces && g->count < MAX_POINTS) g->points[g->count++] = p; }
static float far(struct point a, struct point b) { return root((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y)); }
static void curve(struct svg *g, float scale, struct point a, struct point b, struct point c, struct point d) {
    float size = (far(a, b) + far(b, c) + far(c, d)) * scale;
    int n = size < 4 ? 2 : size > 4000 ? 60 : 2 + (int)root(size);
    for (int i = 1; i <= n; i++) {
        float t = (float)i / n, u = 1 - t, k0 = u * u * u, k1 = 3 * u * u * t, k2 = 3 * u * t * t, k3 = t * t * t;
        to(g, (struct point){ k0 * a.x + k1 * b.x + k2 * c.x + k3 * d.x, k0 * a.y + k1 * b.y + k2 * c.y + k3 * d.y });
    }
}
static void arc(struct svg *g, float scale, struct point a, float rx, float ry, float turn, bool large, bool sweep, struct point b) {
    rx = rx < 0 ? -rx : rx;
    ry = ry < 0 ? -ry : ry;
    if (rx < 1e-4f || ry < 1e-4f || (a.x == b.x && a.y == b.y)) { to(g, b); return; }
    float s, c;
    sine(turn * 3.14159265f / 180, &s, &c);
    float dx = (a.x - b.x) / 2, dy = (a.y - b.y) / 2, x = c * dx + s * dy, y = -s * dx + c * dy, l = x * x / (rx * rx) + y * y / (ry * ry);
    if (l > 1) { l = root(l); rx *= l; ry *= l; }
    float top = rx * rx * ry * ry - rx * rx * y * y - ry * ry * x * x, bottom = rx * rx * y * y + ry * ry * x * x, k = bottom > 0 && top > 0 ? root(top / bottom) : 0;
    if (large == sweep) k = -k;
    float cx = k * rx * y / ry, cy = -k * ry * x / rx, mx = c * cx - s * cy + (a.x + b.x) / 2, my = s * cx + c * cy + (a.y + b.y) / 2;
    float from = angle((y - cy) / ry, (x - cx) / rx), until = angle((-y - cy) / ry, (-x - cx) / rx), all = until - from;
    if (sweep && all < 0) all += 6.2831853f;
    if (!sweep && all > 0) all -= 6.2831853f;
    float size = (rx > ry ? rx : ry) * scale * (all < 0 ? -all : all);
    int n = size < 4 ? 3 : size > 4000 ? 64 : 3 + (int)root(size);
    for (int i = 1; i < n; i++) {
        float ps, pc;
        sine(from + all * i / n, &ps, &pc);
        to(g, (struct point){ mx + c * rx * pc - s * ry * ps, my + s * rx * pc + c * ry * ps });
    }
    to(g, b);
}
static bool flag(const char **p, const char *end, bool *out) {     /* they may stand without a space after them */
    while (*p < end && space(**p)) ++*p;
    if (*p >= end || (**p != '0' && **p != '1')) return false;
    *out = *(*p)++ == '1';
    return true;
}
static void path(struct svg *g, struct str s, float scale) {
    const char *p = s.p, *end = p + s.n;
    struct point at = { 0, 0 }, start = at, ctrl = at;
    char last = 0, op = 0;
    while (p < end && g->count < MAX_POINTS) {
        while (p < end && space(*p)) p++;
        if (p >= end) break;
        if (!(digit(*p) || *p == '-' || *p == '+' || *p == '.')) op = *p++;
        else if (op == 'M') op = 'L';
        else if (op == 'm') op = 'l';
        bool relative = op >= 'a';
        char kind = relative ? op - 32 : op;
        float v[7], ox = relative ? at.x : 0, oy = relative ? at.y : 0;
        if (kind == 'Z') {
            if (g->pieces) g->closed[g->pieces - 1] = true;
            at = start;
            last = 'Z';
            while (p < end && space(*p)) p++;
            if (p < end && (digit(*p) || *p == '-' || *p == '.')) return;
            continue;
        }
        int need = kind == 'M' || kind == 'L' || kind == 'T' ? 2 : kind == 'H' || kind == 'V' ? 1 : kind == 'C' ? 6 : kind == 'S' || kind == 'Q' ? 4 : kind == 'A' ? 3 : 0;
        if (!need) return;
        for (int i = 0; i < need; i++) if (!number(&p, end, &v[i])) return;
        if (last == 'Z' && kind != 'M') begin(g, at);
        struct point to_ = at;
        if (kind == 'M') { at = start = (struct point){ v[0] + ox, v[1] + oy }; begin(g, at); last = kind; continue; }
        if (!g->pieces) return;
        if (kind == 'L') to(g, to_ = (struct point){ v[0] + ox, v[1] + oy });
        else if (kind == 'H') to(g, to_ = (struct point){ v[0] + ox, at.y });
        else if (kind == 'V') to(g, to_ = (struct point){ at.x, v[0] + oy });
        else if (kind == 'C' || kind == 'S') {
            struct point a = last == 'C' || last == 'S' ? (struct point){ 2 * at.x - ctrl.x, 2 * at.y - ctrl.y } : at;
            int i = 0;
            if (kind == 'C') { a = (struct point){ v[0] + ox, v[1] + oy }; i = 2; }
            ctrl = (struct point){ v[i] + ox, v[i + 1] + oy };
            to_ = (struct point){ v[i + 2] + ox, v[i + 3] + oy };
            curve(g, scale, at, a, ctrl, to_);
        } else if (kind == 'Q' || kind == 'T') {
            if (kind == 'Q') { ctrl = (struct point){ v[0] + ox, v[1] + oy }; to_ = (struct point){ v[2] + ox, v[3] + oy }; }
            else { ctrl = last == 'Q' || last == 'T' ? (struct point){ 2 * at.x - ctrl.x, 2 * at.y - ctrl.y } : at; to_ = (struct point){ v[0] + ox, v[1] + oy }; }
            curve(g, scale, at, (struct point){ at.x + (ctrl.x - at.x) * 2 / 3, at.y + (ctrl.y - at.y) * 2 / 3 }, (struct point){ to_.x + (ctrl.x - to_.x) * 2 / 3, to_.y + (ctrl.y - to_.y) * 2 / 3 }, to_);
        } else {
            bool large, sweep;
            if (!flag(&p, end, &large) || !flag(&p, end, &sweep) || !number(&p, end, &v[3]) || !number(&p, end, &v[4])) return;
            to_ = (struct point){ v[3] + ox, v[4] + oy };
            arc(g, scale, at, v[0], v[1], v[2], large, sweep, to_);
        }
        at = to_;
        last = kind;
    }
}

static struct matrix times(struct matrix p, struct matrix q) {
    return (struct matrix){ bounded(p.a * q.a + p.c * q.b), bounded(p.b * q.a + p.d * q.b), bounded(p.a * q.c + p.c * q.d), bounded(p.b * q.c + p.d * q.d),
                            bounded(p.a * q.e + p.c * q.f + p.e), bounded(p.b * q.e + p.d * q.f + p.f) };
}
static struct matrix transform(struct matrix m, struct str s) {
    const char *p = s.p, *end = p + s.n;
    for (int n = 0; p < end && n < 20; n++) {
        while (p < end && space(*p)) p++;
        const char *name = p;
        while (p < end && *p != '(') p++;
        if (p >= end) break;
        int len = p++ - name, count = 0;
        float v[6] = { 0 };
        while (count < 6 && number(&p, end, &v[count])) count++;
        while (p < end && *p != ')') p++;
        p++;
        while (len && space(name[len - 1])) len--;
#define IS(w) (len == sizeof w - 1 && !memcmp(name, w, len))
        if (IS("translate")) m = times(m, (struct matrix){ 1, 0, 0, 1, v[0], v[1] });
        else if (IS("scale")) m = times(m, (struct matrix){ v[0], 0, 0, count > 1 ? v[1] : v[0], 0, 0 });
        else if (IS("matrix") && count == 6) m = times(m, (struct matrix){ v[0], v[1], v[2], v[3], v[4], v[5] });
        else if (IS("rotate")) {
            float si, co;
            sine(v[0] * 3.14159265f / 180, &si, &co);
            m = times(m, (struct matrix){ 1, 0, 0, 1, v[1], v[2] });
            m = times(m, (struct matrix){ co, si, -si, co, 0, 0 });
            m = times(m, (struct matrix){ 1, 0, 0, 1, -v[1], -v[2] });
        }
    }
    return m;
}
static float scale_of(struct matrix m) { float d = m.a * m.d - m.b * m.c; return root(d < 0 ? -d : d); }

static void stroke(struct svg *g, float half, bool round) {     /* each line is an area of its own, all turning the same way */
    for (int k = 0; k < g->pieces; k++) {
        int from = g->starts[k], until = k + 1 < g->pieces ? g->starts[k + 1] : g->count, n = until - from;
        for (int i = 0; i < n; i++) {
            struct point a = g->points[from + i], b = g->points[from + (i + 1) % n];
            if (++g->work > 400000) return;
            bool line = i + 1 < n || (g->closed[k] && n > 1);
            float len = far(a, b);
            if (line && len > 1e-3f) {
                float x = (b.x - a.x) / len * half, y = (b.y - a.y) / len * half;
                struct point q[4] = { { a.x - y, a.y + x }, { a.x + y, a.y - x }, { b.x + y, b.y - x }, { b.x - y, b.y + x } };
                for (int j = 0; j < 4; j++) edge(g, q[j], q[(j + 1) % 4]);
            }
            bool end = !g->closed[k] && (i == 0 || i == n - 1);
            if (half < 0.6f || (end && !round)) continue;
            int sides = half < 2 ? 8 : 16;      /* the corners */
            struct point old = { a.x + half, a.y };
            for (int j = 1; j <= sides; j++) {
                float s, c;
                sine(6.2831853f * j / sides, &s, &c);
                struct point now = { a.x + half * c, a.y + half * s };
                edge(g, old, now);
                old = now;
            }
        }
    }
}
static void draw_shape(struct svg *g, const struct paint *p) {
    if (!g->count || ++g->shapes > MAX_SHAPES || g->painted > MAX_PAINTED) return;
    for (int i = 0; i < g->count; i++) {
        struct point q = g->points[i];
        g->points[i] = (struct point){ bounded(p->m.a * q.x + p->m.c * q.y + p->m.e), bounded(p->m.b * q.x + p->m.d * q.y + p->m.f) };
    }
    if (p->fill >> 24) {
        for (int k = 0; k < g->pieces; k++) {
            int from = g->starts[k], until = k + 1 < g->pieces ? g->starts[k + 1] : g->count;
            for (int i = from; i < until; i++) edge(g, g->points[i], g->points[i + 1 < until ? i + 1 : from]);
        }
        blend(g, p->fill, p->opacity * p->fill_opacity, p->even_odd);
    }
    float half = p->width * scale_of(p->m) / 2;
    if ((p->stroke >> 24) && half > 0) {
        float faint = half < 0.35f ? half / 0.35f : 1;
        stroke(g, half < 0.35f ? 0.35f : half, p->round);
        blend(g, p->stroke, p->opacity * p->stroke_opacity * faint, false);
    }
}

static uint32_t color_of(struct svg *g, struct str s, uint32_t current, uint32_t old) {
    uint32_t c;
    if (!s.n || web_is(s, "inherit")) return old;
    if (web_is(s, "none")) return 0;
    if (s.n > 5 && !memcmp(s.p, "url(", 4)) {   /* a gradient: the color of its first and last step, mixed */
        const char *e = memchr(s.p, ')', s.n), *from = s.p + 4;
        if (!e) return old;
        while (from < e && (*from == '#' || *from == '"' || *from == '\'')) from++;
        while (e > from && (e[-1] == '"' || e[-1] == '\'')) e--;
        struct str id = { from, e - from };
        const char *p = by_id(g, id);
        uint32_t sums[4] = { 0 }, n = 0;
        for (int i = 0; p && i < 40 && p < g->end; i++) {
            struct str tag = tag_at(p, g->end);
            if (!tag.n || (i && tag.n > 3 && (!memcmp(tag.p, "</linear", 8 < tag.n ? 8 : tag.n) || !memcmp(tag.p, "</radial", 8 < tag.n ? 8 : tag.n)))) break;
            if (named(tag, "stop") && web_color(attribute(g, tag, "stop-color"), &c)) { for (int k = 0; k < 4; k++) sums[k] += c >> 8 * k & 255; n++; }
            p = memchr(tag.p + tag.n, '<', g->end - tag.p - tag.n);
        }
        if (!n) return 0xFF808080;
        c = 0;
        for (int k = 0; k < 4; k++) c |= sums[k] / n << 8 * k;
        return c;
    }
    if (web_is(s, "currentcolor") || (s.n > 4 && !memcmp(s.p, "var(", 4))) return current;
    return web_color(s, &c) ? c : old;
}

static const char *element(struct svg *g, const char *p, struct paint paint, int depth, float vw, float vh);
/* All elements up to the closing tag of the one they are in. */
static const char *elements(struct svg *g, const char *p, const struct paint *paint, int depth, float vw, float vh) {
    while (p < g->end && (p = memchr(p, '<', g->end - p))) {
        if (g->end - p >= 4 && !memcmp(p, "<!--", 4)) {
            for (p += 4; p < g->end && !(g->end - p >= 3 && !memcmp(p, "-->", 3)); p++) { }
            continue;
        }
        struct str tag = tag_at(p, g->end);
        if (!tag.n) return g->end;
        if (tag.p[1] == '/') return tag.p + tag.n;
        if (tag.p[1] == '!' || tag.p[1] == '?') { p = tag.p + tag.n; continue; }
        p = element(g, p, *paint, depth, vw, vh);
    }
    return g->end;
}

static struct matrix view(struct str tag, struct matrix m, float w, float h, float *vw, float *vh) {
    struct str box = plain_attribute(tag, "viewBox");
    if (!box.n) box = plain_attribute(tag, "viewbox");
    const char *p = box.p, *end = p + box.n;
    float v[4];
    int n = 0;
    while (n < 4 && box.n && number(&p, end, &v[n])) n++;
    if (n < 4 || v[2] <= 0 || v[3] <= 0) return m;
    float sx = w / v[2], sy = h / v[3];
    if (!web_is(plain_attribute(tag, "preserveAspectRatio"), "none")) sx = sy = sx < sy ? sx : sy;
    *vw = v[2];
    *vh = v[3];
    return times(m, (struct matrix){ sx, 0, 0, sy, (w - v[2] * sx) / 2 - v[0] * sx, (h - v[3] * sy) / 2 - v[1] * sy });
}

static const char *element(struct svg *g, const char *p, struct paint paint, int depth, float vw, float vh) {
    static const char *const hidden[] = { "defs", "symbol", "clipPath", "mask", "linearGradient", "radialGradient", "pattern", "style", "title", "desc", "script", "metadata", "text", "filter",
                                          "marker", "foreignObject", "clippath", NULL };
    struct str tag = tag_at(p, g->end), v;
    const char *after = tag.p + tag.n;
    bool empty = tag.n > 2 && tag.p[tag.n - 2] == '/', used = depth & 1024;
    depth &= 1023;
    if (depth > MAX_NEST || ++g->work > 400000) return g->end;
    bool skip = false;
    for (int i = 0; hidden[i]; i++) skip |= named(tag, hidden[i]);
    if (skip && !(used && named(tag, "symbol"))) {
        if (empty) return after;
        for (int inside = 1; inside && after < g->end && (after = memchr(after, '<', g->end - after));) {
            struct str t = tag_at(after, g->end);
            if (!t.n) return g->end;
            if (t.p[1] == '/') inside--;
            else if (t.p[1] != '!' && t.p[1] != '?' && t.p[t.n - 2] != '/') inside++;
            after = t.p + t.n;
        }
        return after ? after : g->end;
    }
    float full = (vw + vh) / 2;
    if ((v = attribute(g, tag, "color")).n) paint.color = color_of(g, v, paint.color, paint.color);
    paint.fill = color_of(g, attribute(g, tag, "fill"), paint.color, paint.fill);
    paint.stroke = color_of(g, attribute(g, tag, "stroke"), paint.color, paint.stroke);
    paint.width = number_of(attribute(g, tag, "stroke-width"), full, paint.width);
    paint.fill_opacity = number_of(attribute(g, tag, "fill-opacity"), 1, paint.fill_opacity);
    paint.stroke_opacity = number_of(attribute(g, tag, "stroke-opacity"), 1, paint.stroke_opacity);
    paint.opacity *= number_of(attribute(g, tag, "opacity"), 1, 1);
    paint.opacity = paint.opacity < 0 ? 0 : paint.opacity > 1 ? 1 : paint.opacity;
    paint.fill_opacity = paint.fill_opacity < 0 ? 0 : paint.fill_opacity > 1 ? 1 : paint.fill_opacity;
    paint.stroke_opacity = paint.stroke_opacity < 0 ? 0 : paint.stroke_opacity > 1 ? 1 : paint.stroke_opacity;
    if ((v = attribute(g, tag, "fill-rule")).n) paint.even_odd = web_is(v, "evenodd");
    if ((v = attribute(g, tag, "stroke-linecap")).n) paint.round = web_is(v, "round");
    if ((v = plain_attribute(tag, "transform")).n) paint.m = transform(paint.m, v);
    bool shown = !web_is(attribute(g, tag, "display"), "none") && !web_is(attribute(g, tag, "visibility"), "hidden");
#define NUMBER(name, full) number_of(plain_attribute(tag, name), full, 0)
    float scale = scale_of(paint.m);
    g->count = g->pieces = 0;
    if (!shown) paint.opacity = 0;
    else if (named(tag, "path")) path(g, plain_attribute(tag, "d"), scale);
    else if (named(tag, "rect")) {
        float x = NUMBER("x", vw), y = NUMBER("y", vh), w = NUMBER("width", vw), h = NUMBER("height", vh), rx = NUMBER("rx", vw), ry = number_of(plain_attribute(tag, "ry"), vh, rx);
        if (!plain_attribute(tag, "rx").n) rx = ry;
        if (rx > w / 2) rx = w / 2;
        if (ry > h / 2) ry = h / 2;
        if (w > 0 && h > 0) {
            struct point c[4] = { { x + w, y + ry }, { x + w - rx, y + h }, { x, y + h - ry }, { x + rx, y } }, s[4] = { { x + w - rx, y }, { x + w, y + h - ry }, { x + rx, y + h }, { x, y + ry } };
            begin(g, s[0]);
            for (int i = 0; i < 4; i++) {
                if (i) to(g, s[i]);
                if (rx > 0 && ry > 0) arc(g, scale, s[i], rx, ry, 0, false, true, c[i]); else to(g, c[i]);
            }
            g->closed[0] = true;
        }
    } else if (named(tag, "circle") || named(tag, "ellipse")) {
        float x = NUMBER("cx", vw), y = NUMBER("cy", vh), rx = NUMBER("r", full), ry = rx;
        if (named(tag, "ellipse")) { rx = NUMBER("rx", vw); ry = NUMBER("ry", vh); }
        if (rx > 0 && ry > 0) {
            begin(g, (struct point){ x + rx, y });
            arc(g, scale, (struct point){ x + rx, y }, rx, ry, 0, false, true, (struct point){ x - rx, y });
            arc(g, scale, (struct point){ x - rx, y }, rx, ry, 0, false, true, (struct point){ x + rx, y });
            g->closed[0] = true;
        }
    } else if (named(tag, "line")) {
        begin(g, (struct point){ NUMBER("x1", vw), NUMBER("y1", vh) });
        to(g, (struct point){ NUMBER("x2", vw), NUMBER("y2", vh) });
        paint.fill = 0;
    } else if (named(tag, "polygon") || named(tag, "polyline")) {
        v = plain_attribute(tag, "points");
        const char *q = v.p;
        struct point a;
        while (number(&q, v.p + v.n, &a.x) && number(&q, v.p + v.n, &a.y) && g->count < MAX_POINTS) if (g->count) to(g, a); else begin(g, a);
        if (g->pieces) g->closed[0] = named(tag, "polygon");
    } else if (named(tag, "use")) {
        v = plain_attribute(tag, "href");
        if (!v.n) v = plain_attribute(tag, "xlink:href");
        const char *what = v.n > 1 && *v.p == '#' && g->uses++ < MAX_USES ? by_id(g, (struct str){ v.p + 1, v.n - 1 }) : NULL;
        if (what) {
            paint.m = times(paint.m, (struct matrix){ 1, 0, 0, 1, NUMBER("x", vw), NUMBER("y", vh) });
            struct str other = tag_at(what, g->end);
            if (named(other, "symbol") || named(other, "svg"))
                paint.m = view(other, paint.m, number_of(plain_attribute(tag, "width"), vw, vw), number_of(plain_attribute(tag, "height"), vh, vh), &vw, &vh);
            element(g, what, paint, (depth + 4) | 1024, vw, vh);
        }
        return empty ? after : elements(g, after, &(struct paint){ .m = { 1, 0, 0, 1, 0, 0 } }, depth + 1, vw, vh);
    } else if (named(tag, "svg") && depth > 1 && !used) {
        paint.m = times(paint.m, (struct matrix){ 1, 0, 0, 1, NUMBER("x", vw), NUMBER("y", vh) });
        paint.m = view(tag, paint.m, number_of(plain_attribute(tag, "width"), vw, vw), number_of(plain_attribute(tag, "height"), vh, vh), &vw, &vh);
    }
    if (g->count) draw_shape(g, &paint);
    return empty ? after : elements(g, after, &paint, depth + 1, vw, vh);
}

/* ---- the whole picture ---- */
static struct str first_tag(const char *data, size_t size) {
    const char *p = data, *end = data + size;
    while (p && end - p > 5) {
        if (!memcmp(p, "<svg", 4) && (space(p[4]) || p[4] == '>')) return tag_at(p, end);
        if (p - data > 4000) break;
        p = memchr(p + 1, '<', end - p - 1);
    }
    return (struct str){ data, 0 };
}
bool svg_size(const uint8_t *data, size_t size, int *w, int *h, bool *loose) {
    struct str tag = first_tag((const char *)data, size);
    if (!tag.n) return false;
    struct str a = plain_attribute(tag, "width"), b = plain_attribute(tag, "height");
    float x = a.n && a.p[a.n - 1] != '%' ? number_of(a, 0, 0) : 0, y = b.n && b.p[b.n - 1] != '%' ? number_of(b, 0, 0) : 0, vw = 0, vh = 0;
    view(tag, (struct matrix){ 1, 0, 0, 1, 0, 0 }, 1, 1, &vw, &vh);
    *loose = x <= 0 && y <= 0 && vw > 0;
    if (x <= 0 && y <= 0) { x = vw; y = vh; }
    else if (x <= 0) x = vh > 0 ? y * vw / vh : y;
    else if (y <= 0) y = vw > 0 ? x * vh / vw : x;
    if (x <= 0 || y <= 0) { x = 300; y = 150; }
    *w = x < 1 ? 1 : x > 4000 ? 4000 : (int)(x + 0.5f);
    *h = y < 1 ? 1 : y > 4000 ? 4000 : (int)(y + 0.5f);
    return true;
}
const char *svg_decode(const uint8_t *data, size_t size, int w, int h, uint32_t background, uint32_t color, uint32_t fill, uint8_t *to_) {
    struct str tag = first_tag((const char *)data, size);
    struct svg g = { .data = (const char *)data, .end = (const char *)data + size, .w = w, .h = h, .y0 = h, .to = to_ };
    if (!tag.n) return "damaged";
    if (w > MAX_SIDE || h > MAX_SIDE) return "too large";
    size_t area = (size_t)(w + 2) * h * sizeof(float);
    g.sums = image_alloc(area);
    g.points = image_alloc(MAX_POINTS * sizeof *g.points);
    g.starts = image_alloc(MAX_POINTS / 4 * sizeof *g.starts);
    g.closed = image_alloc(MAX_POINTS / 4);
    const char *wrong = g.sums && g.points && g.starts && g.closed ? NULL : "too large for the memory";
    if (!wrong) {
        for (size_t i = 0; i < (size_t)w * h; i++) { to_[i * 3] = background >> 16; to_[i * 3 + 1] = background >> 8; to_[i * 3 + 2] = background; }
        float vw = w, vh = h;
        struct paint p = { .fill = 0xFF000000 | fill, .color = 0xFF000000 | color, .width = 1, .opacity = 1, .fill_opacity = 1, .stroke_opacity = 1 };
        int own_w, own_h;
        bool loose;
        svg_size(data, size, &own_w, &own_h, &loose);
        p.m = (struct matrix){ (float)w / own_w, 0, 0, (float)h / own_h, 0, 0 };        /* without a viewBox */
        struct matrix m = view(tag, (struct matrix){ 1, 0, 0, 1, 0, 0 }, w, h, &vw, &vh);
        if (plain_attribute(tag, "viewBox").n || plain_attribute(tag, "viewbox").n) p.m = m;
        element(&g, tag.p, p, 1, vw, vh);
    }
    image_free(g.sums);
    image_free(g.points);
    image_free(g.starts);
    image_free(g.closed);
    return wrong;
}
