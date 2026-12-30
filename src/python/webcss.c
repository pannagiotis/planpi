/* Reads style sheets and finds out how each element of a page looks. Nothing in a sheet can
 * run. Rules about something that isn't on the page are left out while reading: of large
 * sheets, that is nearly everything. */
#include <stdio.h>
#include <string.h>
#include "web.h"
#include "webtables.h"

enum { MAX_RULES = 40000, MAX_STEPS = 4000 };

static bool space(char c) { return c == ' ' || c == '\n' || c == '\t' || c == '\r' || c == '\f'; }
static char lower(char c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }
static bool digit(char c) { return c >= '0' && c <= '9'; }
static bool letter(char c) { c = lower(c); return c >= 'a' && c <= 'z'; }
static int hex(char c) { return digit(c) ? c - '0' : lower(c) >= 'a' && lower(c) <= 'f' ? lower(c) - 'a' + 10 : -1; }
static bool same(struct str a, struct str b) { return a.n == b.n && !memcmp(a.p, b.p, a.n); }
static bool begins(struct str s, const char *word) { int n = strlen(word); return s.n >= n && web_is((struct str){ s.p, n }, word); }
static bool has(struct str s, const char *word) {
    int n = strlen(word);
    for (int i = 0; i + n <= s.n; i++) if (web_is((struct str){ s.p + i, n }, word)) return true;
    return false;
}

/* Where a value ends: at one of stops, outside of brackets and quotes. */
static const char *until(const char *p, const char *end, const char *stops) {
    int depth = 0;
    for (; p < end; p++) {
        if (*p == '"' || *p == '\'') {
            const char *q = p + 1;
            while (q < end && *q != *p && *q != '\n') q += *q == '\\' && q + 1 < end ? 2 : 1;
            if (q >= end) return end;
            p = q;
        } else if (*p == '\\' && p + 1 < end) p++;
        else if (!depth && strchr(stops, *p) && *p) return p;
        else if (*p == '(' || *p == '[') depth++;
        else if ((*p == ')' || *p == ']') && depth) depth--;
    }
    return end;
}
static struct str piece(struct str *rest, char by) {       /* up to by, which is left out */
    char stops[2] = { by, 0 };
    const char *e = until(rest->p, rest->p + rest->n, stops);
    struct str out = web_trim((struct str){ rest->p, e - rest->p });
    int used = e - rest->p + 1;
    if (used > rest->n) used = rest->n;
    rest->p += used;
    rest->n -= used;
    return out;
}
static struct str word(struct str *rest) {                  /* up to a space */
    *rest = web_trim(*rest);
    const char *e = until(rest->p, rest->p + rest->n, " \t\n\r\f");
    struct str out = { rest->p, e - rest->p };
    rest->n -= out.n;
    rest->p = e;
    *rest = web_trim(*rest);
    return out;
}
static struct str inside(struct str s) {                    /* what is in the brackets of f(...) */
    int i = 0;
    while (i < s.n && s.p[i] != '(') i++;
    if (i == s.n) return (struct str){ s.p, 0 };
    s.p += i + 1;
    s.n -= i + 1;
    if (s.n && s.p[s.n - 1] == ')') s.n--;
    return web_trim(s);
}
static struct str unquoted(struct str s) {
    s = web_trim(s);
    if (s.n >= 2 && (*s.p == '"' || *s.p == '\'') && s.p[s.n - 1] == *s.p) { s.p++; s.n -= 2; }
    return s;
}

/* ---- numbers, lengths, colors ---- */
static bool number(struct str *s, float *out) {
    const char *p = s->p, *end = p + s->n;
    bool minus = p < end && *p == '-';
    if (p < end && (*p == '-' || *p == '+')) p++;
    float v = 0, part = 1;
    const char *from = p;
    while (p < end && digit(*p)) { if (v < 1e9f) v = v * 10 + (*p - '0'); p++; }
    if (p + 1 < end && *p == '.' && digit(p[1]))
        for (p++; p < end && digit(*p); p++) { part /= 10; v += (*p - '0') * part; }
    if (p == from) return false;
    if (p + 1 < end && lower(*p) == 'e' && (digit(p[1]) || (p + 2 < end && p[1] == '-' && digit(p[2])))) {
        bool down = p[1] == '-';
        int e = 0;
        for (p += down ? 2 : 1; p < end && digit(*p); p++) if (e < 40) e = e * 10 + *p - '0';
        while (e-- > 0 && v < 1e9f) v = down ? v / 10 : v * 10;
    }
    if (v > 1e7f) v = 1e7f;
    *out = minus ? -v : v;
    s->n -= p - s->p;
    s->p = p;
    return true;
}
static bool only_number(struct str s, float *out) { s = web_trim(s); return number(&s, out) && !s.n; }

struct units { float em, rem, wide, high; };
struct value { float px, pct; bool plain; };        /* plain: a number without a unit */

static bool sum(struct str *s, const struct units *u, struct value *out, int depth);
static bool calculate(struct str f, const struct units *u, struct value *out, int depth) {
    if (depth > 12) return false;
    struct str args = inside(f);
    bool least = begins(f, "min("), most = begins(f, "max("), clamp = begins(f, "clamp(");
    if (!least && !most && !clamp && !begins(f, "calc(") && !begins(f, "-webkit-calc(") && !begins(f, "(")) return false;
    struct value v[3];
    int n = 0;
#define ROUGH(v) ((v).px + (v).pct * u->wide / 100)
    while (args.n) {
        struct str one = piece(&args, ',');
        struct value x;
        if (!sum(&one, u, &x, depth + 1) || web_trim(one).n) return false;
        if (n && !clamp) { if (least ? ROUGH(x) < ROUGH(v[0]) : ROUGH(x) > ROUGH(v[0])) v[0] = x; }
        else if (n < 3) v[n] = x;
        n++;
    }
    if (!n || (clamp && n != 3)) return false;
    if (clamp) {
        if (ROUGH(v[1]) > ROUGH(v[2])) v[1] = v[2];
        if (ROUGH(v[1]) > ROUGH(v[0])) v[0] = v[1];
    }
    *out = v[0];
    return true;
}
static bool one_value(struct str *s, const struct units *u, struct value *out, int depth) {
    *s = web_trim(*s);
    if (!s->n) return false;
    if (*s->p == '(' || letter(*s->p) || (*s->p == '-' && s->n > 1 && letter(s->p[1]))) {
        const char *p = s->p, *end = p + s->n;
        while (p < end && *p != '(') p++;
        int level = 0;
        for (; p < end; p++) { if (*p == '(') level++; else if (*p == ')' && !--level) { p++; break; } }
        struct str f = { s->p, p - s->p };
        s->n -= f.n;
        s->p = p;
        return calculate(f, u, out, depth);
    }
    float v;
    if (!number(s, &v)) return false;
    int n = 0;
    while (n < s->n && (letter(s->p[n]) || s->p[n] == '%')) n++;
    struct str unit = { s->p, n };
    s->p += n;
    s->n -= n;
    *out = (struct value){ 0 };
    if (!n) { out->px = v; out->plain = true; return true; }
    static const struct { const char *name; float px; } known[] = { { "px", 1 }, { "pt", 4 / 3.0f }, { "pc", 16 }, { "in", 96 }, { "cm", 37.8f }, { "mm", 3.78f }, { "q", 0.945f } };
    for (size_t i = 0; i < sizeof known / sizeof *known; i++) if (web_is(unit, known[i].name)) { out->px = v * known[i].px; return true; }
    if (*unit.p == '%') out->pct = v;
    else if (web_is(unit, "em")) out->px = v * u->em;
    else if (web_is(unit, "rem")) out->px = v * u->rem;
    else if (web_is(unit, "ch") || web_is(unit, "ex") || web_is(unit, "cap") || web_is(unit, "ic")) out->px = v * u->em / 2;
    else if (web_is(unit, "lh") || web_is(unit, "rlh")) out->px = v * u->em * 1.2f;
    else if (n >= 2 && n <= 5 && (has(unit, "vw") || has(unit, "vi") || has(unit, "cqw") || has(unit, "vmax"))) out->px = v * u->wide / 100;
    else if (n >= 2 && n <= 5 && (has(unit, "vh") || has(unit, "vb") || has(unit, "cqh") || has(unit, "vmin"))) out->px = v * u->high / 100;
    else return false;
    return true;
}
static bool product(struct str *s, const struct units *u, struct value *out, int depth) {
    if (!one_value(s, u, out, depth)) return false;
    for (;;) {
        *s = web_trim(*s);
        if (!s->n || (*s->p != '*' && *s->p != '/')) return true;
        bool by = *s->p == '/';
        struct value b;
        s->p++;
        s->n--;
        if (!one_value(s, u, &b, depth)) return false;
        if (by) { if (!b.plain || !b.px) return false; out->px /= b.px; out->pct /= b.px; }
        else if (b.plain) { out->px *= b.px; out->pct *= b.px; }
        else if (out->plain) { b.px *= out->px; b.pct *= out->px; *out = b; }
        else return false;
    }
}
static bool sum(struct str *s, const struct units *u, struct value *out, int depth) {
    if (!product(s, u, out, depth)) return false;
    for (;;) {
        *s = web_trim(*s);
        if (!s->n || (*s->p != '+' && *s->p != '-')) return true;
        float sign = *s->p == '-' ? -1 : 1;
        struct value b;
        s->p++;
        s->n--;
        if (!product(s, u, &b, depth)) return false;
        out->px += sign * b.px;
        out->pct += sign * b.pct;
        out->plain &= b.plain;
    }
}
static float limit(float v, float most) { return v != v ? 0 : v > most ? most : v < -most ? -most : v; }
static bool length(struct str s, const struct units *u, struct len *out) {
    s = web_trim(s);
    if (web_is(s, "auto") || web_is(s, "none") || web_is(s, "normal")) { *out = (struct len){ .kind = L_AUTO }; return true; }
    if (has(s, "fit-content")) { *out = (struct len){ .kind = L_FIT }; return true; }
    if (web_is(s, "min-content")) { *out = (struct len){ .kind = L_MIN }; return true; }
    if (web_is(s, "max-content")) { *out = (struct len){ .kind = L_MAX }; return true; }
    if (web_is(s, "stretch") || has(s, "fill-available")) { *out = (struct len){ .pct = 100, .kind = L_SET }; return true; }
    struct value v;
    if (!one_value(&s, u, &v, 0) || web_trim(s).n || (v.plain && v.px)) return false;
    *out = (struct len){ limit(v.px, 1e6f), limit(v.pct, 1e5f), L_SET };
    return true;
}

uint32_t web_mix(uint32_t over, uint32_t under) {
    uint32_t a = over >> 24, out = 0xFF000000;
    if (a == 255) return over;
    for (int s = 0; s < 24; s += 8) out |= ((over >> s & 255) * a + (under >> s & 255) * (255 - a) + 127) / 255 << s;
    return out;
}
static uint32_t rgba(float r, float g, float b, float a) {
    float v[4] = { b, g, r, a * 255 };
    uint32_t out = 0;
    for (int i = 0; i < 4; i++) out |= (uint32_t)(v[i] < 0 || v[i] != v[i] ? 0 : v[i] > 255 ? 255 : v[i] + 0.5f) << 8 * i;
    return out;
}
static bool channel(struct str *s, float full, float *out) {
    while (s->n && (space(*s->p) || *s->p == ',' || *s->p == '/')) s->p++, s->n--;
    if (begins(*s, "none")) { *out = 0; s->p += 4; s->n -= 4; return true; }
    if (!number(s, out)) return false;
    if (s->n && *s->p == '%') { *out = *out * full / 100; s->p++; s->n--; }
    while (s->n && (letter(*s->p))) s->p++, s->n--;
    return true;
}
static float cube(float x) { return x * x * x; }
static float gamma_of(float v) {                    /* linear light to what a screen wants */
    if (v <= 0.0031308f) return v < 0 ? 0 : v * 12.92f * 255;
    if (v >= 1) return 255;
    float y = v;                                    /* v ** (1/2.4), by Newton on y ** 12 = v ** 5 */
    float t = v * v * v * v * v;
    y = 0.5f + v / 2;
    for (int i = 0; i < 40; i++) {
        float y2 = y * y, y4 = y2 * y2, y11 = y4 * y4 * y2 * y, d = (y11 * y - t) / (12 * y11);
        y -= d;
        if (d < 1e-5f && d > -1e-5f) break;
    }
    return (1.055f * y - 0.055f) * 255;
}
static float sine(float x) {                        /* degrees */
    while (x < 0) x += 360;
    while (x >= 360) x -= 360;
    float sign = 1;
    if (x > 180) { x -= 180; sign = -1; }
    float t = x * (180 - x);
    return sign * 4 * t / (40500 - t);
}
bool web_color(struct str s, uint32_t *out) {
    s = web_trim(s);
    if (!s.n) return false;
    if (*s.p == '#') {
        uint32_t v = 0;
        int n = s.n - 1;
        for (int i = 1; i < s.n; i++) { if (hex(s.p[i]) < 0 || n > 8) return false; v = v << 4 | hex(s.p[i]); }
        if (n == 3) v = v << 4 | 15, n = 4;
        if (n == 4) { uint32_t w = 0; for (int i = 0; i < 4; i++) w |= (v >> 4 * i & 15) * 17 << 8 * i; v = w; n = 8; }
        else if (n == 6) v = v << 8 | 255, n = 8;
        *out = v >> 8 | v << 24;
        return n == 8;
    }
    if (web_is(s, "transparent")) { *out = 0; return true; }
    int lo = 0, hi = sizeof colors / sizeof *colors;
    while (lo < hi && s.n < 24 && s.p[s.n - 1] != ')') {
        int mid = (lo + hi) / 2, i = 0;
        const char *c = colors[mid].name;
        while (i < s.n && c[i] == lower(s.p[i])) i++;
        int d = i == s.n ? -(c[i] != 0) : lower(s.p[i]) - c[i];
        if (!d) { *out = 0xFF000000 | colors[mid].color; return true; }
        if (d < 0) hi = mid; else lo = mid + 1;
    }
    struct str in = inside(s);
    float a, b, c, alpha = 1;
    if (begins(s, "light-dark(")) return web_color(piece(&in, ','), out);
    if (begins(s, "color-mix(")) {                  /* half of each, or the one that isn't transparent */
        piece(&in, ',');
        struct str one = piece(&in, ',');
        return web_color(word(&one), out);
    }
    if (begins(s, "rgb")) {
        if (!channel(&in, 255, &a) || !channel(&in, 255, &b) || !channel(&in, 255, &c)) return false;
        channel(&in, 1, &alpha);
        *out = rgba(a, b, c, alpha);
        return true;
    }
    if (begins(s, "hsl")) {
        if (!channel(&in, 360, &a) || !channel(&in, 100, &b) || !channel(&in, 100, &c)) return false;
        channel(&in, 1, &alpha);
        a = limit(a, 36000);
        while (a < 0) a += 360;
        while (a >= 360) a -= 360;
        b = b < 0 ? 0 : b > 100 ? 1 : b / 100;
        c = c < 0 ? 0 : c > 100 ? 1 : c / 100;
        float m = b * (c < 1 - c ? c : 1 - c), v[3];
        static const int from[3] = { 0, 8, 4 };
        for (int i = 0; i < 3; i++) {
            float k = from[i] + a / 30;
            if (k >= 12) k -= 12;
            float t = k - 3 < 9 - k ? k - 3 : 9 - k;
            t = t > 1 ? 1 : t < -1 ? -1 : t;
            v[i] = 255 * (c - m * t);
        }
        *out = rgba(v[0], v[1], v[2], alpha);
        return true;
    }
    if (begins(s, "oklch(") || begins(s, "oklab(")) {
        bool polar = begins(s, "oklch(");
        if (!channel(&in, 1, &a) || !channel(&in, 0.4f, &b) || !channel(&in, polar ? 360 : 0.4f, &c)) return false;
        channel(&in, 1, &alpha);
        if (polar) { float turn = limit(c, 36000), chroma = b; b = chroma * sine(turn + 90); c = chroma * sine(turn); }
        float l = cube(a + 0.3963378f * b + 0.2158038f * c), m = cube(a - 0.1055613f * b - 0.0638542f * c), t = cube(a - 0.0894842f * b - 1.2914855f * c);
        *out = rgba(gamma_of(4.0767417f * l - 3.3077116f * m + 0.2309699f * t), gamma_of(-1.2684380f * l + 2.6097574f * m - 0.3413194f * t),
                    gamma_of(-0.0041961f * l - 0.7034186f * m + 1.7076147f * t), alpha);
        return true;
    }
    return false;
}

/* ---- conditions ---- */
static bool feature(struct web *w, struct str s) {
    struct units u = { 16, 16, w->width, w->height };
    const char *colon = memchr(s.p, ':', s.n);
    struct len v;
    if (!colon) {
        bool compares = memchr(s.p, '<', s.n) || memchr(s.p, '>', s.n);
        if (!compares) return web_is(s, "width") || web_is(s, "height") || web_is(s, "color") || web_is(s, "hover") || web_is(s, "any-hover") || web_is(s, "pointer") || web_is(s, "grid");
        float before = 0;                           /* 400px <= width < 900px */
        char op = 0;
        bool equal = false, first = true;
        while (s.n) {
            const char *e = s.p;
            while (e < s.p + s.n && *e != '<' && *e != '>' && *e != '=') e++;
            struct str one = web_trim((struct str){ s.p, e - s.p });
            float now;
            if (web_is(one, "width")) now = w->width;
            else if (web_is(one, "height")) now = w->height;
            else if (length(one, &u, &v) && v.kind == L_SET) now = v.px;
            else return false;
            if (!first && !(op == '<' ? before < now || (equal && before == now) : op == '>' ? before > now || (equal && before == now) : before == now)) return false;
            first = false;
            before = now;
            s.n -= e - s.p;
            s.p = e;
            if (!s.n) break;
            op = *s.p;
            s.p++, s.n--;
            equal = s.n && *s.p == '=';
            if (equal) s.p++, s.n--;
        }
        return true;
    }
    struct str name = web_trim((struct str){ s.p, colon - s.p }), value = web_trim((struct str){ colon + 1, s.p + s.n - colon - 1 });
    bool least = begins(name, "min-"), most = begins(name, "max-");
    if (least || most) {
        struct str what = { name.p + 4, name.n - 4 };
        bool wide = web_is(what, "width") || web_is(what, "device-width");
        if (web_is(what, "resolution") || web_is(what, "device-pixel-ratio")) { float n; return number(&value, &n) && (least ? n <= 1 : n >= 1); }
        if (!wide && !web_is(what, "height") && !web_is(what, "device-height")) return false;
        if (!length(value, &u, &v) || v.kind != L_SET) return false;
        int size = wide ? w->width : w->height;
        return least ? size >= v.px : size <= v.px;
    }
    static const char *const yes[][2] = { { "prefers-color-scheme", "light" }, { "hover", "hover" }, { "any-hover", "hover" }, { "pointer", "fine" }, { "any-pointer", "fine" },
        { "prefers-reduced-motion", "reduce" }, { "scripting", "none" }, { "prefers-contrast", "no-preference" }, { "forced-colors", "none" } };
    for (size_t i = 0; i < sizeof yes / sizeof *yes; i++) if (web_is(name, yes[i][0]) && web_is(value, yes[i][1])) return true;
    return web_is(name, "orientation") && web_is(value, w->width >= w->height ? "landscape" : "portrait");
}
static bool condition(struct web *w, struct str s, int depth) {
    if (depth > 8) return false;
    s = web_trim(s);
    if (begins(s, "not ") || begins(s, "not(")) return !condition(w, (struct str){ s.p + 3, s.n - 3 }, depth + 1);
    if (begins(s, "only ")) { s.p += 5; s.n -= 5; }
    bool result = true, or = false;
    while (s.n) {
        s = web_trim(s);
        bool one;
        if (*s.p == '(') {
            const char *e = until(s.p + 1, s.p + s.n, ")");
            struct str in = { s.p + 1, e - s.p - 1 };
            one = in.n && (memchr(in.p, '(', in.n) || begins(web_trim(in), "not ")) && !memchr(in.p, ':', (const char *)memchr(in.p, '(', in.n) ? (size_t)((const char *)memchr(in.p, '(', in.n) - in.p) : 0)
                ? condition(w, in, depth + 1) : feature(w, web_trim(in));
            int used = e - s.p + (e < s.p + s.n);
            s.p += used;
            s.n -= used;
        } else {
            int n = 0;
            while (n < s.n && !space(s.p[n]) && s.p[n] != '(') n++;
            struct str name = { s.p, n };
            s.p += n;
            s.n -= n;
            if (!n) { s.p++; s.n--; continue; }
            if (web_is(name, "and")) { or = false; continue; }
            if (web_is(name, "or")) { or = true; continue; }
            if (web_is(name, "not")) { bool rest = !condition(w, s, depth + 1); return or ? result || rest : result && rest; }
            one = web_is(name, "all") || web_is(name, "screen");
        }
        result = or ? result || one : result && one;
    }
    return result;
}
bool web_condition(struct web *w, struct str media) {
    media = web_trim(media);
    if (!media.n) return true;
    while (media.n) { struct str one = piece(&media, ','); if (condition(w, one, 0)) return true; }
    return false;
}

/* ---- properties ---- */
#define PROPS(X) X(color) X(background) X(background_color) X(background_image) X(background_size) X(background_position) X(background_repeat) X(margin) X(margin_top) \
    X(margin_right) X(margin_bottom) X(margin_left) X(padding) X(padding_top) X(padding_right) X(padding_bottom) X(padding_left) X(border) X(border_top) X(border_right) \
    X(border_bottom) X(border_left) X(border_color) X(border_width) X(border_style) X(border_top_color) X(border_right_color) X(border_bottom_color) X(border_left_color) \
    X(border_top_width) X(border_right_width) X(border_bottom_width) X(border_left_width) X(border_top_style) X(border_right_style) X(border_bottom_style) X(border_left_style) \
    X(border_radius) X(border_collapse) X(border_spacing) X(width) X(height) X(min_width) X(max_width) X(min_height) X(max_height) X(display) X(float) X(clear) X(position) \
    X(visibility) X(opacity) X(text_align) X(white_space) X(text_transform) X(text_decoration) X(text_decoration_line) X(text_indent) X(text_overflow) X(font) X(font_size) X(font_weight) \
    X(font_style) X(font_family) X(line_height) X(list_style) X(list_style_type) X(overflow) X(overflow_x) X(overflow_y) X(box_sizing) X(vertical_align) X(object_fit) \
    X(top) X(right) X(bottom) X(left) X(inset) X(flex) X(flex_basis) X(flex_grow) X(flex_shrink) X(flex_direction) X(flex_wrap) X(flex_flow) X(gap) X(grid_gap) X(column_gap) \
    X(row_gap) X(grid_column_gap) X(grid_row_gap) X(justify_content) X(justify_items) X(justify_self) X(align_items) X(align_self) X(place_content) X(place_items) X(place_self) X(order) \
    X(grid) X(grid_template) X(grid_template_columns) X(grid_template_rows) X(grid_template_areas) X(grid_auto_rows) X(grid_auto_flow) X(grid_area) X(grid_column) X(grid_column_start) \
    X(grid_column_end) X(grid_row) X(grid_row_start) X(grid_row_end) X(content) X(clip) X(clip_path) X(transform) X(aspect_ratio) X(all) X(mask) X(mask_image) X(_webkit_mask) \
    X(_webkit_mask_image) X(margin_inline) X(margin_block) X(padding_inline) X(padding_block) X(margin_inline_start) X(margin_inline_end) X(margin_block_start) X(margin_block_end) \
    X(padding_inline_start) X(padding_inline_end) X(padding_block_start) X(padding_block_end) X(inset_inline) X(inset_block) X(inset_inline_start) X(inset_inline_end) X(inset_block_start) \
    X(inset_block_end) X(_webkit_line_clamp) X(line_clamp) X(inline_size) X(max_inline_size) X(block_size) X(_webkit_box_orient) X(translate) X(z_index) X(fill)
enum {
    C_NONE,
#define X(n) C_##n,
    PROPS(X)
#undef X
    C_LAST, C_VARIABLE
};
static const char *const prop_names[] = {
    "",
#define X(n) #n,
    PROPS(X)
#undef X
};
/* A hash table of the names; the same for all, so it does no harm if two programs make it at once. */
static uint8_t prop_slots[1024];
static volatile bool props_ready;
_Static_assert(C_LAST < 256, "properties fit in a byte");
static uint32_t prop_hash(const char *p, int n) { uint32_t h = 5381; while (n--) { char c = lower(*p++); h = h * 33 ^ (c == '-' ? '_' : c); } return h ^ h >> 10; }
static bool is_prop(struct str s, const char *name) {
    int i = 0;
    for (; i < s.n && name[i]; i++) { char c = lower(s.p[i]); if ((c == '-' ? '_' : c) != name[i]) return false; }
    return i == s.n && !name[i];
}
static int property(struct str s) {
    if (!props_ready) {
        for (int i = 1; i < C_LAST; i++) {
            uint32_t h = prop_hash(prop_names[i], strlen(prop_names[i]));
            while (prop_slots[h & 1023] && prop_slots[h & 1023] != i) h++;
            prop_slots[h & 1023] = i;
        }
        props_ready = true;
    }
    if (s.n > 2 && s.p[0] == '-' && s.p[1] == '-') return C_VARIABLE;
    if (begins(s, "-webkit-flex") || begins(s, "-webkit-box-sizing")) { s.p += 8; s.n -= 8; }
    if (s.n > 28 || !s.n) return 0;
    for (uint32_t h = prop_hash(s.p, s.n); prop_slots[h & 1023]; h++) if (is_prop(s, prop_names[prop_slots[h & 1023]])) return prop_slots[h & 1023];
    return 0;
}

/* ---- rules ---- */
struct decl { struct str name, value; uint8_t prop; bool important, var; };
struct block_of { struct str text; struct decl *decls; int count; bool read; };
enum { S_ATTR, S_NTH, S_NOT, S_IS, S_LINK, S_ROOT, S_EMPTY, S_ONLY, S_CHECKED, S_DISABLED, S_ENABLED, S_NEVER };
struct test { uint8_t kind, op; bool type, last; int name, a, b; struct str value; struct selector **list; int count; struct test *next; };
struct part { char relation; int tag, id, class_count; int *classes; struct test *tests; };
struct selector { int count; uint32_t weight; struct part parts[]; };
struct rule { struct rule *next; struct selector *selector; struct block_of *block; uint32_t order; uint8_t origin, pseudo; };
/* The names of an element's classes, found out once. */
struct classes { const struct node *of; int count; int names[24]; };
struct rules {
    struct classes seen[128];
    struct rule **by_name, *any;                /* by the id, class or tag of the last part */
    int names;
    uint32_t count;
    struct kept { struct kept *next; struct style *parent, *style, *pseudo[2]; uint32_t hash; int count; struct str own; struct rule *rules[]; } *kept[1024];
    int steps;
    float rem;
    struct str root_size;
};

static struct str name_at(struct web *w, const char **p, const char *end) {
    const char *from = *p, *q = from;
    bool escaped = false;
    while (q < end && (letter(*q) || digit(*q) || *q == '-' || *q == '_' || (uint8_t)*q >= 128 || *q == '\\')) {
        if (*q == '\\') {
            escaped = true;
            if (++q >= end) break;
            if (hex(*q) >= 0) {                 /* a space after the digits belongs to them */
                for (int i = 0; i < 6 && q < end && hex(*q) >= 0; i++) q++;
                if (q < end && *q == ' ') q++;
                continue;
            }
        }
        q++;
    }
    *p = q;
    if (!escaped) return (struct str){ from, q - from };
    char *out = web_alloc(w, q - from + 4), *to = out;
    while (from < q) {
        if (*from != '\\') { *to++ = *from++; continue; }
        if (++from >= q) break;
        int n = 0;
        uint32_t c = 0;
        while (n < 6 && from + n < q && hex(from[n]) >= 0) c = c << 4 | hex(from[n++]);
        if (!n) { *to++ = *from++; continue; }
        from += n;
        if (from < q && *from == ' ') from++;
        if (!c || c > 0x10FFFF || (c >= 0xD800 && c < 0xE000)) c = '?';
        char buf[4];
        int size = web_put_utf8(buf, c) - buf;
        if (size > n + 1) size = n + 1;
        memcpy(to, buf, size);
        to += size;
    }
    return (struct str){ out, to - out };
}

static struct selector *read_selector(struct web *w, struct str s, int depth, bool *hopeless);

static bool read_nth(struct str s, struct test *t) {
    char buf[24];
    int n = 0;
    for (int i = 0; i < s.n; i++) {
        if (space(s.p[i])) continue;
        if (n >= 20) return false;
        buf[n++] = lower(s.p[i]);
    }
    struct str x = { buf, n };
    if (web_is(x, "odd")) { t->a = 2; t->b = 1; return true; }
    if (web_is(x, "even")) { t->a = 2; t->b = 0; return true; }
    const char *at = memchr(buf, 'n', n);
    float a = 0, b = 0;
    if (at) {
        struct str left = { buf, at - buf }, right = { at + 1, buf + n - at - 1 };
        if (!left.n || (left.n == 1 && *left.p == '+')) a = 1;
        else if (left.n == 1 && *left.p == '-') a = -1;
        else if (!only_number(left, &a)) return false;
        if (right.n && !only_number(right, &b)) return false;
    } else if (!only_number(x, &b)) return false;
    t->a = limit(a, 10000);
    t->b = limit(b, 10000);
    return true;
}

/* 1: it is there, 0: nothing to test, -1: it can never be true */
static int pseudo_class(struct web *w, struct str name, struct str in, int depth, struct test *t) {
    if (web_is(name, "not") || web_is(name, "is") || web_is(name, "where") || web_is(name, "matches") || web_is(name, "-webkit-any") || web_is(name, "-moz-any")) {
        bool not = web_is(name, "not");
        if (depth > 3) return -1;
        t->kind = not ? S_NOT : S_IS;
        t->list = web_alloc(w, 16 * sizeof *t->list);
        while (in.n && t->count < 16) {
            bool never = false;
            struct selector *s = read_selector(w, piece(&in, ','), depth + 1, &never);
            if (s && !never) t->list[t->count++] = s;
        }
        if (!t->count) return not ? 0 : -1;
        return 1;
    }
    static const struct { const char *name; uint8_t kind; } simple[] = { { "link", S_LINK }, { "any-link", S_LINK }, { "root", S_ROOT }, { "empty", S_EMPTY }, { "checked", S_CHECKED },
        { "disabled", S_DISABLED }, { "enabled", S_ENABLED }, { "only-child", S_ONLY }, { "only-of-type", S_ONLY } };
    for (size_t i = 0; i < sizeof simple / sizeof *simple; i++)
        if (web_is(name, simple[i].name)) { t->kind = simple[i].kind; t->type = web_is(name, "only-of-type"); return 1; }
    t->kind = S_NTH;
    t->b = 1;
    t->type = has(name, "of-type");
    t->last = has(name, "last");
    if (web_is(name, "first-child") || web_is(name, "last-child") || web_is(name, "first-of-type") || web_is(name, "last-of-type")) return 1;
    if (begins(name, "nth-")) return read_nth(in, t) ? 1 : -1;
    return web_is(name, "scope") || web_is(name, "valid") || web_is(name, "read-write") || web_is(name, "defined") ? 0 : -1;
}

/* hopeless: a name in it isn't on the page. Returns NULL if it is wrong or can't be true. */
static struct selector *read_selector(struct web *w, struct str s, int depth, bool *hopeless) {
    enum { MOST = 24 };
    struct part parts[MOST];
    int classes[MOST][12];
    int count = 0;
    uint32_t weight = 0;
    char relation = ' ';
    bool begun = false;
    s = web_trim(s);
    const char *p = s.p, *end = p + s.n;
    while (p < end) {
        char c = *p;
        if (space(c) || c == '>' || c == '+' || c == '~') {
            if (begun) { begun = false; relation = ' '; }
            if (!space(c)) { if (relation != ' ' || !count) return NULL; relation = c; }
            p++;
            continue;
        }
        if (!begun) {
            if (count == MOST) return NULL;
            begun = true;
            parts[count] = (struct part){ .relation = relation, .classes = classes[count] };
            count++;
        }
        struct part *now = &parts[count - 1];
        if (c == '*') p++;
        else if (c == '.' || c == '#') {
            p++;
            struct str name = name_at(w, &p, end);
            if (!name.n) return NULL;
            int number = web_find_name(w, name.p, name.n);
            if (!number) { *hopeless = true; return NULL; }
            if (c == '#') { now->id = number; weight += 1 << 20; }
            else if (now->class_count < 12) { now->classes[now->class_count++] = number; weight += 1 << 10; }
            else return NULL;
        } else if (c == '[') {
            const char *close = until(p + 1, end, "]");
            if (close >= end) return NULL;
            struct str in = web_trim((struct str){ p + 1, close - p - 1 });
            struct test *t = web_alloc(w, sizeof *t);
            t->kind = S_ATTR;
            int n = 0;
            while (n < in.n && in.p[n] != '=') n++;
            if (n < in.n) {
                t->op = '=';
                t->value = web_trim((struct str){ in.p + n + 1, in.n - n - 1 });
                if (t->value.n > 2 && space(t->value.p[t->value.n - 2])) t->value = web_trim((struct str){ t->value.p, t->value.n - 2 });     /* i or s */
                t->value = unquoted(t->value);
                if (n && strchr("~|^$*", in.p[n - 1])) t->op = in.p[--n];
                if (!t->value.n && t->op != '=') return NULL;
            }
            struct str name = web_trim((struct str){ in.p, n });
            if (!name.n || name.n > 40) return NULL;
            char low[40];
            for (int i = 0; i < name.n; i++) low[i] = lower(name.p[i]);
            t->name = web_attribute_name(w, low, name.n);
            if (!t->name) { *hopeless = true; return NULL; }
            t->next = now->tests;
            now->tests = t;
            weight += 1 << 10;
            p = close + 1;
        } else if (c == ':') {
            if (++p < end && *p == ':') return NULL;
            struct str name = name_at(w, &p, end), in = { p, 0 };
            if (p < end && *p == '(') {
                const char *close = until(p + 1, end, ")");
                in = web_trim((struct str){ p + 1, close - p - 1 });
                p = close < end ? close + 1 : end;
            }
            struct test *t = web_alloc(w, sizeof *t);
            int is = pseudo_class(w, name, in, depth, t);
            if (is < 0) return NULL;
            if (t->kind == S_NOT || t->kind == S_IS) {
                uint32_t most = 0;
                for (int i = 0; i < t->count; i++) if (t->list[i]->weight > most) most = t->list[i]->weight;
                if (!web_is(name, "where")) weight += most;
            } else weight += 1 << 10;
            if (is) { t->next = now->tests; now->tests = t; }
        } else {
            struct str name = name_at(w, &p, end);
            if (!name.n || now->tag || now->id || now->class_count || now->tests || name.n > 40) return NULL;
            char low[40];
            for (int i = 0; i < name.n; i++) low[i] = lower(name.p[i]);
            now->tag = web_find_name(w, low, name.n);
            if (!now->tag) { *hopeless = true; return NULL; }
            weight++;
        }
    }
    if (!count || (!begun && relation != ' ')) return NULL;
    struct selector *out = web_alloc(w, sizeof *out + count * sizeof *parts);
    out->count = count;
    out->weight = weight;
    for (int i = 0; i < count; i++) {
        out->parts[i] = parts[i];
        int n = parts[i].class_count;
        out->parts[i].classes = n ? web_alloc(w, n * sizeof(int)) : NULL;
        if (n) memcpy(out->parts[i].classes, parts[i].classes, n * sizeof(int));
    }
    return out;
}

static struct str without_comments(struct web *w, struct str s) {
    const char *p = s.p, *end = p + s.n;
    bool any = false;
    while (!any && (p = memchr(p, '/', end - p))) { any = p + 1 < end && p[1] == '*'; p++; }
    if (!any) return s;
    char *out = web_alloc(w, s.n), *to = out;
    p = s.p;
    while (p < end) {
        const char *from = p;
        while ((p = memchr(p, '/', end - p)) && !(p + 1 < end && p[1] == '*')) p++;
        if (!p) p = end;
        memcpy(to, from, p - from);
        to += p - from;
        if (p >= end) break;
        for (p += 2; (p = memchr(p, '*', end - p)) && !(p + 1 < end && p[1] == '/'); p++) { }
        if (!p) break;
        p += 2;
    }
    return (struct str){ out, to - out };
}

/* Where the block ends that begins after p: the place of its }. */
static const char *block_end(const char *p, const char *end) {
    int depth = 1;
    for (; p < end; p++) {
        if (*p == '{') depth++;
        else if (*p == '}') { if (!--depth) return p; }
        else if (*p == '\\') p++;
        else if (*p == '"' || *p == '\'') {
            const char *q = p + 1;
            while (q < end && *q != *p && *q != '\n') q += *q == '\\' ? 2 : 1;
            if (q < end && *q == *p) p = q;
        }
    }
    return end;
}

static bool supported(struct str s) {
    if (begins(s, "not") || has(s, "selector(")) return false;
    while (s.n) {                               /* (display: grid) and (gap: 1px) */
        const char *open = memchr(s.p, '(', s.n);
        if (!open) break;
        while (open + 1 < s.p + s.n && (open[1] == '(' || space(open[1]))) open++;
        const char *colon = memchr(open, ':', s.p + s.n - open);
        if (!colon) return false;
        if (!property(web_trim((struct str){ open + 1, colon - open - 1 }))) return false;
        const char *close = until(colon, s.p + s.n, ")");
        s.n -= close - s.p;
        s.p = close;
    }
    return true;
}

static void add_rule(struct web *w, struct str selectors, struct str text, int origin) {
    struct rules *r = w->rules;
    struct block_of *block = NULL;
    while (selectors.n) {
        struct str s = piece(&selectors, ',');
        int pseudo = 0;
        for (int i = 0; i < 2 && s.n; i++) {
            const char *name = i ? "after" : "before";
            int n = strlen(name) + 1;
            if (s.n >= n && s.p[s.n - n] == ':' && web_is((struct str){ s.p + s.n - n + 1, n - 1 }, name)) {
                s.n -= n;
                if (s.n && s.p[s.n - 1] == ':') s.n--;
                pseudo = i + 1;
            }
        }
        bool whole = pseudo && (!s.n || space(s.p[s.n - 1]) || strchr(">+~", s.p[s.n - 1]));      /* "p ::before": of anything in it */
        if (whole) {
            char *copy = web_alloc(w, s.n + 1);
            memcpy(copy, s.p, s.n);
            copy[s.n] = '*';
            s = (struct str){ copy, s.n + 1 };
        }
        bool hopeless = false;
        struct selector *selector = read_selector(w, s, 0, &hopeless);
        if (!selector || r->count >= MAX_RULES) continue;
        if (!block) { block = web_alloc(w, sizeof *block); block->text = text; }
        struct rule *rule = web_alloc(w, sizeof *rule);
        if (pseudo) selector->weight++;
        *rule = (struct rule){ .selector = selector, .block = block, .order = r->count++, .origin = origin, .pseudo = pseudo };
        struct part *last = &selector->parts[selector->count - 1];
        int key = last->id ? last->id : last->class_count ? last->classes[last->class_count - 1] : last->tag;
        struct rule **to = key && key < r->names ? &r->by_name[key] : &r->any;
        rule->next = *to;
        *to = rule;
    }
}

static void read_rules(struct web *w, const char *p, const char *end, int origin, int depth, struct str outer) {
    if (depth > 12) return;
    while (p < end) {
        web_tick(w);
        while (p < end && (space(*p) || *p == ';' || *p == '}')) p++;
        if (p >= end) return;
        if (end - p > 4 && !memcmp(p, "<!--", 4)) { p += 4; continue; }
        if (end - p > 3 && !memcmp(p, "-->", 3)) { p += 3; continue; }
        const char *stop = until(p, end, "{;");
        if (stop >= end) return;
        if (*stop == ';') { p = stop + 1; continue; }       /* @charset, @import, or nonsense */
        const char *close = block_end(stop + 1, end);
        struct str head = web_trim((struct str){ p, stop - p }), text = { stop + 1, close - stop - 1 };
        p = close + 1;
        if (*head.p == '@') {
            int n = 1;
            while (n < head.n && (letter(head.p[n]) || head.p[n] == '-')) n++;
            struct str name = { head.p, n }, rest = web_trim((struct str){ head.p + n, head.n - n });
            bool in = web_is(name, "@media") ? web_condition(w, rest) : web_is(name, "@supports") ? supported(rest) : web_is(name, "@layer") || web_is(name, "@scope");
            if (web_is(name, "@container")) {
                while (rest.n && *rest.p != '(') rest.p++, rest.n--;        /* its name; as if it were the window */
                in = web_condition(w, rest);
            }
            if (in) {
                if (outer.n) add_rule(w, outer, text, origin);
                read_rules(w, text.p, text.p + text.n, origin, depth + 1, outer);
            }
            continue;
        }
        if (outer.n) {                          /* a rule in a rule: & or a space for the one around it */
            struct str all = head;
            char *made = NULL;
            int size = 0;
            while (all.n && size < 4000) {
                struct str one = piece(&all, ','), o = outer;
                while (o.n && size < 4000) {
                    struct str around = piece(&o, ',');
                    bool ands = memchr(one.p, '&', one.n) != NULL;
                    char *next = web_alloc(w, size + (one.n + 1) * (around.n + 2) + 8 > 60000 ? 60000 : size + (one.n + 1) * (around.n + 2) + 8);
                    if (size + (one.n + 1) * (around.n + 2) + 8 > 60000) break;
                    if (size) { memcpy(next, made, size); next[size++] = ','; }
                    if (!ands) { memcpy(next + size, around.p, around.n); size += around.n; next[size++] = ' '; }
                    for (int i = 0; i < one.n; i++) {
                        if (one.p[i] == '&') { memcpy(next + size, around.p, around.n); size += around.n; }
                        else next[size++] = one.p[i];
                    }
                    made = next;
                }
            }
            head = (struct str){ made, size };
        }
        if (!head.n) continue;
        const char *brace = memchr(text.p, '{', text.n);
        if (brace) {                            /* rules in it: they come after its own declarations */
            struct str own = { text.p, 0 };
            const char *q = text.p, *to = text.p + text.n;
            while (q < to) {
                const char *e = until(q, to, "{;");
                if (e < to && *e == '{') break;
                q = e < to ? e + 1 : to;
                own.n = q - text.p;
            }
            add_rule(w, head, own, origin);
            read_rules(w, q, to, origin, depth + 1, head);
        } else if (text.n > 2) add_rule(w, head, text, origin);
    }
}

int web_find_imports(struct web *w, int number) {
    struct str s = w->sheets[number].data = without_comments(w, w->sheets[number].data);
    int found = 0, depth = 0;
    for (int i = w->sheets[number].from; i >= 0 && depth < 5; i = w->sheets[i].from) depth++;
    while (depth < 4 && found < 10 && w->sheet_count < 100) {
        s = web_trim(s);
        if (!s.n || *s.p != '@') break;
        struct str one = piece(&s, ';');
        if (begins(one, "@charset") || (begins(one, "@layer") && !memchr(one.p, '{', one.n))) continue;
        if (!begins(one, "@import")) break;
        one.p += 7;
        one.n -= 7;
        struct str address = word(&one);
        address = unquoted(begins(address, "url(") ? inside(address) : address);
        while (begins(one, "layer") || begins(one, "supports(")) word(&one);
        if (!address.n) continue;
        struct sheet *to = web_add_sheet(w, number + found);
        to->external = true;
        to->href = address;
        to->media = one;
        found++;
        to->from = number + found;
    }
    for (int i = 0; i < found; i++) w->sheets[number + i].from = number + found;
    return found;
}

/* ---- which rules fit ---- */
static bool fits(struct web *w, const struct selector *s, int i, const struct node *e);

static bool test(struct web *w, const struct test *t, const struct node *e) {
    const struct str *have;
    switch (t->kind) {
    case S_ATTR: {
        if (!(have = web_attr(e, t->name))) return false;
        struct str h = *have, v = t->value;
        switch (t->op) {
        case 0: return true;
        case '=': return same(h, v);
        case '^': return h.n >= v.n && !memcmp(h.p, v.p, v.n);
        case '$': return h.n >= v.n && !memcmp(h.p + h.n - v.n, v.p, v.n);
        case '|': return h.n >= v.n && !memcmp(h.p, v.p, v.n) && (h.n == v.n || h.p[v.n] == '-');
        case '*': for (int k = 0; k + v.n <= h.n; k++) if (!memcmp(h.p + k, v.p, v.n)) return true; return false;
        }
        while (h.n) { if (same(word(&h), v)) return true; }
        return false;
    }
    case S_NTH: {
        int n = 1;
        if (!t->type && !t->last && w->rules != w->asking) n = e->index + 1;
        else if (e->parent) {
            const struct node *c = t->last ? e->next : e->parent->first;
            for (; c && c != e; c = c->next) n += c->tag && (!t->type || c->tag == e->tag);
            w->rules->steps += n;
        }
        return t->a ? (n - t->b) % t->a == 0 && (n - t->b) / t->a >= 0 : n == t->b;
    }
    case S_NOT: case S_IS:
        for (int i = 0; i < t->count; i++) if (fits(w, t->list[i], t->list[i]->count - 1, e)) return t->kind == S_IS;
        return t->kind == S_NOT;
    case S_LINK: return e->tag == T_a && web_attr(e, A_href);
    case S_ROOT: return e == w->root;
    case S_EMPTY: return !e->first;
    case S_ONLY:
        if (e->parent) for (const struct node *c = e->parent->first; c; c = c->next) if (c != e && c->tag && (!t->type || c->tag == e->tag)) return false;
        return true;
    case S_CHECKED: return e->on || web_attr(e, A_selected);
    case S_DISABLED: return web_attr(e, A_disabled) != NULL;
    case S_ENABLED: return !web_attr(e, A_disabled) && (e->tag == T_input || e->tag == T_button || e->tag == T_select || e->tag == T_textarea);
    }
    return false;
}

static void read_classes(struct web *w, const struct node *e, struct classes *c) {
    c->of = e;
    c->count = 0;
    struct str s = web_get(e, A_class);
    const char *p = s.p, *end = p + s.n;
    while (p < end && c->count < 24) {
        while (p < end && space(*p)) p++;
        const char *from = p;
        while (p < end && !space(*p)) p++;
        if (p > from) c->names[c->count++] = web_find_name(w, from, p - from);
    }
}
static const struct classes *classes_of(struct web *w, const struct node *e) {
    struct classes *c = &w->rules->seen[e->number & 127];
    if (c->of != e) read_classes(w, e, c);
    return c;
}

static bool part_fits(struct web *w, const struct part *p, const struct node *e) {
    if (p->tag && p->tag != e->tag) return false;
    if (p->id) { struct str id = web_get(e, A_id); if (!id.n || web_find_name(w, id.p, id.n) != p->id) return false; }
    if (p->class_count) {
        const struct classes *c = classes_of(w, e);
        for (int i = 0; i < p->class_count; i++) {
            int k = 0;
            while (k < c->count && c->names[k] != p->classes[i]) k++;
            if (k == c->count) return false;
        }
    }
    for (const struct test *t = p->tests; t; t = t->next) if (!test(w, t, e)) return false;
    return true;
}

static bool fits(struct web *w, const struct selector *s, int i, const struct node *e) {
    if (++w->rules->steps > w->most_steps || !part_fits(w, &s->parts[i], e)) return false;
    if (!i) return true;
    char relation = s->parts[i].relation;
    if (relation == ' ' || relation == '>') {
        for (const struct node *up = e->parent; up; up = up->parent) {
            if (fits(w, s, i - 1, up)) return true;
            if (relation == '>') return false;
        }
        return false;
    }
    if (!e->parent) return false;
    const struct node *before = NULL;
    for (const struct node *c = e->parent->first; c && c != e; c = c->next) {
        if (!c->tag) continue;
        if (relation == '~' && fits(w, s, i - 1, c)) return true;
        before = c;
    }
    return relation == '+' && before && fits(w, s, i - 1, before);
}

/* ---- declarations ---- */
static void read_block(struct web *w, struct block_of *b) {
    b->read = true;
    struct str s = b->text;
    enum { AT_ONCE = 64 };
    int room = 0;
    while (s.n && b->count < 3000) {
        struct str one = piece(&s, ';');
        const char *colon = memchr(one.p, ':', one.n);
        if (!colon) continue;
        struct decl d = { .name = web_trim((struct str){ one.p, colon - one.p }), .value = web_trim((struct str){ colon + 1, one.p + one.n - colon - 1 }) };
        d.prop = property(d.name);
        if (!d.prop) continue;
        for (int i = d.value.n - 1; i >= 0 && i > d.value.n - 16; i--)
            if (d.value.p[i] == '!') {
                d.important = web_is(web_trim((struct str){ d.value.p + i + 1, d.value.n - i - 1 }), "important");
                d.value = web_trim((struct str){ d.value.p, i });
                break;
            }
        if (!d.value.n && d.prop != C_VARIABLE) continue;
        d.var = has(d.value, "var(");
        b->decls = web_grow(w, b->decls, &room, b->count + 1, sizeof *b->decls);
        b->decls[b->count++] = d;
    }
}

static struct str *variable(struct scope *s, struct str name) {
    uint32_t h = prop_hash(name.p, name.n);
    for (; s; s = s->outer)
        for (struct variable *v = s->slots[h & 31]; v; v = v->next) if (same(v->name, name)) return &v->value;
    return NULL;
}

/* Puts the values of variables in place of var(--name); false if one has none. */
static bool substitute(struct web *w, struct str s, struct scope *vars, struct str *out, int depth, int *budget) {
    enum { LONGEST = 8000 };
    char *buf = NULL;
    int size = 0, room = 0;
    const char *p = s.p, *end = p + s.n;
    while (p < end) {
        const char *q = p;
        while (q < end && !(end - q > 4 && lower(*q) == 'v' && begins((struct str){ q, end - q }, "var(") && (q == s.p || !(letter(q[-1]) || q[-1] == '-')))) q++;
        struct str value = { NULL, 0 };
        const char *after = q;
        if (q < end) {
            const char *close = until(q + 4, end, ")");
            struct str in = { q + 4, close - q - 4 }, name = piece(&in, ','), *found = variable(vars, name);
            after = close < end ? close + 1 : end;
            if (--*budget < 0 || depth > 12) return false;
            bool ok = found && (has(*found, "var(") ? substitute(w, *found, vars, &value, depth + 1, budget) : (value = *found, true));
            if (!ok || !found) {
                if (close == q + 4 + name.n && !in.n) return false;       /* nothing given instead */
                if (!substitute(w, in, vars, &value, depth + 1, budget)) return false;
            }
        }
        int need = size + (q - p) + value.n + 2;
        if (need > LONGEST) return false;
        buf = web_grow(w, buf, &room, need, 1);
        memcpy(buf + size, p, q - p);
        size += q - p;
        if (value.n) memcpy(buf + size, value.p, value.n);
        size += value.n;
        p = after;
    }
    *out = web_trim((struct str){ size ? buf : "", size });
    return true;
}

struct look { struct web *w; struct style *s; const struct style *parent; struct units u; };

static int choice(struct str v, const char *const *names) {
    for (int i = 0; names[i]; i++) if (web_is(v, names[i])) return i;
    return -1;
}
static int alignment(struct str v) {
    static const char *const names[] = { "start", "center", "end", "stretch", "baseline", "space-between", "space-around", "space-evenly", "auto", "flex-start", "flex-end", "left", "right",
                                         "normal", "self-start", "self-end", NULL };
    static const uint8_t is[] = { AL_START, AL_CENTER, AL_END, AL_STRETCH, AL_BASELINE, AL_BETWEEN, AL_AROUND, AL_EVENLY, AL_AUTO, AL_START, AL_END, AL_START, AL_END, AL_STRETCH, AL_START, AL_END };
    if (begins(v, "safe ") || begins(v, "last ") || begins(v, "first ")) word(&v);
    int i = choice(v, names);
    return i < 0 ? -1 : is[i];
}

static bool four(struct look *l, struct str v, struct len out[4]) {
    struct len x[4];
    int n = 0;
    while (v.n) if (n == 4 || !length(word(&v), &l->u, &x[n++])) return false;
    if (!n) return false;
    out[TOP] = x[0];
    out[RIGHT] = n > 1 ? x[1] : x[0];
    out[BOTTOM] = n > 2 ? x[2] : x[0];
    out[LEFT] = n > 3 ? x[3] : out[RIGHT];
    return true;
}
static void two(struct look *l, struct str v, struct len *a, struct len *b) {
    struct len x, y;
    if (!length(word(&v), &l->u, &x)) return;
    y = x;
    if (v.n && !length(v, &l->u, &y)) return;
    *a = x;
    *b = y;
}

static int border_style(struct str v) {
    static const char *const names[] = { "none", "hidden", "solid", "dotted", "dashed", "double", "groove", "ridge", "inset", "outset", NULL };
    int i = choice(v, names);
    return i < 0 ? -1 : i > 1;
}
static bool border_width(struct look *l, struct str v, uint16_t *out) {
    struct len x;
    if (web_is(v, "thin")) x.px = 1;
    else if (web_is(v, "medium")) x.px = 3;
    else if (web_is(v, "thick")) x.px = 5;
    else if (!length(v, &l->u, &x) || x.kind != L_SET) return false;
    *out = x.px <= 0 ? 0 : x.px < 1 ? 1 : x.px > 200 ? 200 : (int)x.px;
    return true;
}
static bool color_of(struct look *l, struct str v, uint32_t *out) {
    if (web_is(v, "currentcolor")) { *out = l->s->color; return true; }
    return web_color(v, out);
}
static void border(struct look *l, struct str v, int from, int to) {
    uint16_t wide = 3;
    int style = 0;
    uint32_t c = l->s->color;
    while (v.n) {
        struct str x = word(&v);
        int st = border_style(x);
        if (st >= 0) style = st;
        else if (!border_width(l, x, &wide)) color_of(l, x, &c);
    }
    for (int i = from; i <= to; i++) { l->s->border[i] = wide; l->s->border_style[i] = style; l->s->border_color[i] = c; }
}

static struct str image_address(struct web *w, struct str v) {
    struct str s = unquoted(inside(v));
    if (memchr(s.p, '\\', s.n)) {
        char *copy = web_alloc(w, s.n), *to = copy;
        for (int i = 0; i < s.n; i++) if (s.p[i] != '\\') *to++ = s.p[i];
        s = (struct str){ copy, to - copy };
    }
    return s;
}
static bool gradient(struct str v, uint32_t *out) {        /* one color for all of it */
    struct str in = inside(v);
    int n = 0;
    uint32_t sums[4] = { 0 };
    while (in.n) {
        struct str one = piece(&in, ',');
        uint32_t c;
        if (!web_color(word(&one), &c)) continue;
        for (int i = 0; i < 4; i++) sums[i] += c >> 8 * i & 255;
        n++;
    }
    *out = 0;
    for (int i = 0; i < 4 && n; i++) *out |= sums[i] / n << 8 * i;
    return n > 0;
}
static bool background_word(struct look *l, struct str v) {
    struct style *s = l->s;
    uint32_t c;
    if (begins(v, "url(")) { s->image = image_address(l->w, v); return true; }
    if (begins(v, "image-set(") || begins(v, "-webkit-image-set(")) { struct str in = inside(v), one = piece(&in, ','); one = word(&one); s->image = begins(one, "url(") ? image_address(l->w, one) : unquoted(one); return true; }
    if (has(v, "gradient(")) { if (!s->paint_color && gradient(v, &c)) { s->paint_color = c; s->paint = 1; } return true; }
    if (web_is(v, "none")) { s->image.n = 0; return true; }
    if (color_of(l, v, &c)) { if ((c >> 24) || !s->paint) { s->paint_color = c; s->paint = 1; } return true; }
    return false;
}
static void image_place(struct look *l, struct str v) {
    struct style *s = l->s;
    int n = 0;
    s->image_px = s->image_py = 0;
    while (v.n && n < 4) {
        struct str x = word(&v);
        struct len at;
        if (web_is(x, "left")) s->image_x = 0;
        else if (web_is(x, "right")) s->image_x = 100;
        else if (web_is(x, "top")) s->image_y = 0;
        else if (web_is(x, "bottom")) s->image_y = 100;
        else if (web_is(x, "center")) { if (n) s->image_y = 50; else s->image_x = s->image_y = 50; }
        else if (length(x, &l->u, &at)) { int p = at.pct < 0 ? 0 : at.pct > 100 ? 100 : (int)at.pct; if (n) { s->image_y = p; s->image_py = at.px; } else { s->image_x = p; s->image_px = at.px; s->image_y = 50; s->image_py = 0; } }
        n++;
    }
}
static void image_size(struct look *l, struct str v) {
    struct style *s = l->s;
    if (web_is(v, "cover")) s->image_fit = FIT_COVER;
    else if (web_is(v, "contain")) s->image_fit = FIT_CONTAIN;
    else {
        s->image_fit = FIT_AUTO;
        s->image_w = s->image_h = (struct len){ 0 };
        length(word(&v), &l->u, &s->image_w);
        if (v.n) length(v, &l->u, &s->image_h);
    }
}

static void families(struct style *s, struct str v) {
    while (v.n) {
        struct str f = unquoted(piece(&v, ','));
        static const char *const mono[] = { "mono", "courier", "consol", "menlo", "typewriter", NULL }, *const serif[] = { "times", "georgia", "garamond", "cambria", "palatino", "baskerville", NULL },
            *const sans[] = { "sans", "arial", "helvetica", "verdana", "tahoma", "roboto", "segoe", "inter", "system-ui", "ubuntu", "calibri", "trebuchet", "grotesk", "gothic", NULL };
        for (int i = 0; mono[i]; i++) if (has(f, mono[i])) { s->family = 2; return; }
        for (int i = 0; sans[i]; i++) if (has(f, sans[i])) { s->family = 0; return; }
        for (int i = 0; serif[i]; i++) if (has(f, serif[i])) { s->family = 1; return; }
        if (has(f, "serif")) { s->family = 1; return; }
    }
}
static bool font_size(struct look *l, struct str v) {
    static const char *const names[] = { "medium", "small", "x-small", "xx-small", "large", "x-large", "xx-large", "xxx-large", NULL };
    static const uint8_t sizes[] = { 16, 13, 10, 9, 18, 24, 32, 48 };
    int i = choice(v, names);
    struct units u = l->u;
    struct len x;
    u.em = l->parent->size;
    if (i >= 0) l->s->size = sizes[i];
    else if (web_is(v, "smaller")) l->s->size = l->parent->size * 0.83f;
    else if (web_is(v, "larger")) l->s->size = l->parent->size * 1.2f;
    else if (length(v, &u, &x) && x.kind == L_SET) l->s->size = x.px + x.pct * l->parent->size / 100;
    else return false;
    l->s->size = l->s->size < 0 ? 0 : l->s->size > 300 ? 300 : l->s->size;
    return true;
}
static void line_height(struct look *l, struct str v) {
    float n;
    struct len x;
    if (web_is(v, "normal")) { l->s->line = 0; l->s->line_px = false; }
    else if (only_number(v, &n)) { l->s->line = n < 0 ? 0 : n > 20 ? 20 : n; l->s->line_px = false; }
    else if (length(v, &l->u, &x) && x.kind == L_SET) { float px = x.px + x.pct * l->s->size / 100; l->s->line = px < 0 ? 0 : px > 2000 ? 2000 : px; l->s->line_px = true; }
}
static void weight(struct style *s, const struct style *parent, struct str v) {
    float n;
    if (only_number(v, &n)) s->bold = n >= 600;
    else if (web_is(v, "bold") || web_is(v, "bolder")) s->bold = true;
    else if (web_is(v, "lighter")) s->bold = false;
    else if (web_is(v, "normal")) s->bold = false;
    (void)parent;
}
static void font(struct look *l, struct str v) {
    l->s->bold = l->s->italic = false;
    while (v.n) {
        struct str rest = v, x = word(&v), size = piece(&x, '/');
        float n;
        if (web_is(size, "italic") || web_is(size, "oblique")) l->s->italic = true;
        else if (web_is(size, "bold") || only_number(size, &n)) weight(l->s, l->parent, size);
        else if (web_is(size, "normal") || web_is(size, "small-caps")) { }
        else if (font_size(l, size)) {
            l->u.em = l->s->size;
            l->s->line = 0;
            l->s->line_px = false;
            if (x.n) line_height(l, x);
            if (v.n && *v.p == '/') { word(&v); }
            families(l->s, v);
            return;
        } else { (void)rest; return; }
    }
}

static struct track one_track(struct look *l, struct str v) {
    struct track t = { 0 };
    float n;
    if (v.n > 2 && web_is((struct str){ v.p + v.n - 2, 2 }, "fr") && only_number((struct str){ v.p, v.n - 2 }, &n)) { t.kind = TRACK_FR; t.fr = n < 0 ? 0 : n; return t; }
    if (begins(v, "minmax(")) {
        struct str in = inside(v), least = piece(&in, ',');
        struct len x;
        t = one_track(l, in);
        if (length(least, &l->u, &x) && x.kind == L_SET) t.least = x;
        else if (t.kind == TRACK_LEN && t.len.pct == 100) t.kind = TRACK_FR, t.fr = 1;
        return t;
    }
    if (begins(v, "fit-content(")) return t;
    if (web_is(v, "min-content")) t.kind = TRACK_MIN;
    else if (web_is(v, "max-content")) t.kind = TRACK_MAX;
    else if (length(v, &l->u, &t.len) && t.len.kind == L_SET) t.kind = TRACK_LEN;
    return t;
}
enum { MAX_TRACKS = 60 };
static struct tracks *tracks(struct look *l, struct str v) {
    struct track t[MAX_TRACKS];
    int count = 0, fill = -1;
    if (web_is(v, "none") || web_is(v, "auto") || web_is(v, "subgrid")) return NULL;
    while (v.n && count < MAX_TRACKS) {
        struct str x = word(&v);
        if (*x.p == '[') continue;
        if (!begins(x, "repeat(")) { t[count++] = one_track(l, x); continue; }
        struct str in = inside(x), times = piece(&in, ',');
        float n = 1;
        if (!only_number(times, &n)) fill = count;
        int from = count;
        for (int i = 0; i < n && i < MAX_TRACKS; i++) {
            struct str one = in;
            while (one.n && count < MAX_TRACKS) { struct str y = word(&one); if (*y.p != '[') t[count++] = one_track(l, y); if (fill >= 0) break; }
            if (count == from) break;
        }
    }
    if (!count) return NULL;
    struct tracks *out = web_alloc(l->w, sizeof *out + count * sizeof *t);
    out->count = count;
    out->fill = fill;
    memcpy(out->t, t, count * sizeof *t);
    return out;
}
static struct areas *areas(struct look *l, struct str v) {
    struct area a[MAX_TRACKS];
    int count = 0, row = 0, columns = 0;
    const char *p = v.p, *end = p + v.n;
    while (row < MAX_TRACKS && p < end) {
        while (p < end && *p != '"' && *p != '\'') p++;
        if (p >= end) break;
        const char *close = memchr(p + 1, *p, end - p - 1);
        if (!close) break;
        struct str line = { p + 1, close - p - 1 };
        p = close + 1;
        int column = 0;
        for (line = web_trim(line); line.n && column < MAX_TRACKS; column++) {
            struct str name = word(&line);
            if (*name.p == '.') continue;
            int i = 0;
            while (i < count && !same(a[i].name, name)) i++;
            if (i == count) { if (count == MAX_TRACKS) continue; a[count++] = (struct area){ name, row, column, row + 1, column + 1 }; continue; }
            a[i].r1 = row + 1;
            if (column < a[i].c0) a[i].c0 = column;
            if (column + 1 > a[i].c1) a[i].c1 = column + 1;
        }
        if (column > columns) columns = column;
        row++;
    }
    if (!count) return NULL;
    struct areas *out = web_alloc(l->w, sizeof *out + count * sizeof *a);
    out->count = count;
    out->rows = row;
    out->columns = columns;
    memcpy(out->a, a, count * sizeof *a);
    return out;
}
static struct line grid_line(struct str v) {
    struct line out = { 0 };
    bool span = false;
    while (v.n) {
        struct str x = word(&v);
        float n;
        if (web_is(x, "span")) { span = true; if (!out.span) out.span = 1; }
        else if (only_number(x, &n)) { int i = limit(n, 1000); if (span) out.span = i < 1 ? 1 : i; else out.at = i; }
        else if (!web_is(x, "auto")) out.name = x;
    }
    return out;
}

static struct str content(struct look *l, struct str v) {
    char *out = web_alloc(l->w, v.n * 3 + 1), *to = out;
    while (v.n) {
        struct str x = word(&v);
        if (*x.p == '/') break;
        if (web_is(x, "open-quote")) { to = web_put_utf8(to, 0x201C); continue; }
        if (web_is(x, "close-quote")) { to = web_put_utf8(to, 0x201D); continue; }
        if (*x.p != '"' && *x.p != '\'') continue;
        x = unquoted(x);
        for (int i = 0; i < x.n; i++) {
            if (x.p[i] != '\\') { *to++ = x.p[i]; continue; }
            int n = 0;
            uint32_t c = 0;
            while (n < 6 && i + 1 + n < x.n && hex(x.p[i + 1 + n]) >= 0) c = c << 4 | hex(x.p[i + 1 + n++]);
            if (!n) { if (++i < x.n) *to++ = x.p[i]; continue; }
            i += n;
            if (i + 1 < x.n && space(x.p[i + 1])) i++;
            if (c < 32 || c > 0x10FFFF || (c >= 0xD800 && c < 0xE000)) c = ' ';
            to = web_put_utf8(to, c);
        }
    }
    /* From a font of pictures, which isn't here: nothing */
    for (const char *p = out; p < to;) { uint32_t c = web_utf8(&p, to); if ((c >= 0xE000 && c < 0xF900) || c > 0xF0000) return (struct str){ out, 0 }; }
    return (struct str){ out, to - out };
}

static void set(struct look *l, int prop, struct str v, struct str raw_name);
static void copy_from(struct look *l, int prop, const struct style *from) {      /* inherit, initial */
    struct style *s = l->s;
    switch (prop) {
    case C_color: s->color = from->color; break;
    case C_font_size: s->size = from->size; l->u.em = s->size; break;
    case C_font_weight: s->bold = from->bold; break;
    case C_font_style: s->italic = from->italic; break;
    case C_font_family: s->family = from->family; break;
    case C_font: s->size = from->size; s->bold = from->bold; s->italic = from->italic; s->family = from->family; s->line = from->line; s->line_px = from->line_px; break;
    case C_line_height: s->line = from->line; s->line_px = from->line_px; break;
    case C_text_align: s->align = from->align; break;
    case C_white_space: s->white = from->white; break;
    case C_text_transform: s->caps = from->caps; break;
    case C_text_decoration: case C_text_decoration_line: s->underline = from->underline; s->strike = from->strike; break;
    case C_visibility: s->invisible = from->invisible; break;
    case C_list_style: case C_list_style_type: s->list = from->list; break;
    case C_background: case C_background_color: s->paint = from->paint; s->paint_color = from->paint_color; if (prop == C_background) s->image = from->image; break;
    case C_display: s->display = from->display; break;
    case C_width: s->width = from->width; break;
    case C_height: s->height = from->height; break;
    case C_min_height: s->min_h = from->min_h; break;
    case C_max_height: s->max_h = from->max_h; break;
    case C_max_width: s->max_w = from->max_w; break;
    case C_min_width: s->min_w = from->min_w; break;
    case C_position: s->position = from->position; break;
    case C_float: s->side = from->side; break;
    case C_margin: memcpy(s->margin, from->margin, sizeof s->margin); break;
    case C_padding: memcpy(s->padding, from->padding, sizeof s->padding); break;
    case C_margin_top: case C_margin_right: case C_margin_bottom: case C_margin_left: s->margin[prop - C_margin_top] = from->margin[prop - C_margin_top]; break;
    case C_padding_top: case C_padding_right: case C_padding_bottom: case C_padding_left: s->padding[prop - C_padding_top] = from->padding[prop - C_padding_top]; break;
    case C_top: case C_right: case C_bottom: case C_left: s->inset[prop - C_top] = from->inset[prop - C_top]; break;
    case C_border: memcpy(s->border, from->border, sizeof s->border); memcpy(s->border_style, from->border_style, 4); memcpy(s->border_color, from->border_color, sizeof s->border_color); break;
    case C_opacity: s->invisible &= from->invisible; break;
    case C_overflow: s->clip = from->clip; break;
    case C_box_sizing: s->border_box = from->border_box; break;
    case C_content: s->has_content = from->has_content; s->content = from->content; break;
    case C_vertical_align: s->valign = from->valign; break;
    }
}

static struct style plain_style(void) {
    struct style s = { 0 };
    s.color = 0xFF202428;
    s.back = 0xFFFFFFFF;
    s.size = 16;
    s.shrink = 1;
    s.items = s.justify_items = AL_STRETCH;
    s.self = s.justify_self = AL_AUTO;
    s.justify = AL_START;
    s.image_fit = FIT_AUTO;
    s.image_repeat = 1;
    s.margin[0] = s.margin[1] = s.margin[2] = s.margin[3] = (struct len){ .kind = L_SET };
    memcpy(s.padding, s.margin, sizeof s.margin);
    return s;
}

static void set(struct look *l, int prop, struct str v, struct str raw_name) {
    struct style *s = l->s;
    struct len x;
    float n;
    int i;
    uint32_t c;
    (void)raw_name;
    if (web_is(v, "inherit")) { copy_from(l, prop, l->parent); return; }
    if (web_is(v, "initial") || web_is(v, "unset") || web_is(v, "revert") || web_is(v, "revert-layer")) {
        bool inherited = prop == C_color || (prop >= C_text_align && prop <= C_text_transform) || (prop >= C_font && prop <= C_list_style_type) || prop == C_visibility;
        struct style plain = plain_style();
        copy_from(l, prop, inherited && !web_is(v, "initial") ? l->parent : &plain);
        return;
    }
    switch (prop) {
    case C_color: if (web_color(v, &c)) s->color = c; break;
    case C_background_color: if (color_of(l, v, &c)) { s->paint = 1; s->paint_color = c; } break;
    case C_background_image: background_word(l, v); break;
    case C_background: {
        s->paint = 1;
        s->paint_color = 0;
        s->image.n = 0;
        s->image_x = s->image_y = 0;
        s->image_px = s->image_py = 0;
        s->image_fit = FIT_AUTO;
        s->image_w = s->image_h = (struct len){ 0 };
        s->image_repeat = 1;
        while (v.n) {                           /* several, of which the last is behind the others */
            struct str one = piece(&v, ',');
            bool after = false, placed = false;
            struct str place = { 0 };
            while (one.n) {
                const char *slash = until(one.p, one.p + one.n, " /\t\n\r\f");
                struct str w = { one.p, slash - one.p };
                if (!w.n && one.n && *one.p == '/') { one.p++; one.n--; after = true; one = web_trim(one); continue; }
                one.n -= w.n;
                one.p = slash;
                one = web_trim(one);
                if (begins(w, "no-repeat")) s->image_repeat = 0;
                else if (background_word(l, w)) { }
                else if (after) { image_size(l, w); after = false; }
                else if (web_is(w, "left") || web_is(w, "right") || web_is(w, "top") || web_is(w, "bottom") || web_is(w, "center") || length(w, &l->u, &x)) {
                    if (!placed) { place.p = w.p; placed = true; }
                    place.n = w.p + w.n - place.p;
                }
            }
            if (placed) image_place(l, place);
        }
        break;
    }
    case C_background_size: v = piece(&v, ','); image_size(l, v); break;
    case C_background_position: v = piece(&v, ','); image_place(l, v); break;
    case C_background_repeat: s->image_repeat = !begins(v, "no-repeat"); break;
    case C_margin: { struct len f[4]; if (four(l, v, f)) memcpy(s->margin, f, sizeof f); break; }
    case C_padding: { struct len f[4]; if (four(l, v, f)) memcpy(s->padding, f, sizeof f); break; }
    case C_inset: { struct len f[4]; if (four(l, v, f)) memcpy(s->inset, f, sizeof f); break; }
    case C_margin_top: case C_margin_right: case C_margin_bottom: case C_margin_left: if (length(v, &l->u, &x)) s->margin[prop - C_margin_top] = x; break;
    case C_padding_top: case C_padding_right: case C_padding_bottom: case C_padding_left: if (length(v, &l->u, &x)) s->padding[prop - C_padding_top] = x; break;
    case C_top: case C_right: case C_bottom: case C_left: if (length(v, &l->u, &x)) s->inset[prop - C_top] = x; break;
    case C_margin_inline: two(l, v, &s->margin[LEFT], &s->margin[RIGHT]); break;
    case C_margin_block: two(l, v, &s->margin[TOP], &s->margin[BOTTOM]); break;
    case C_padding_inline: two(l, v, &s->padding[LEFT], &s->padding[RIGHT]); break;
    case C_padding_block: two(l, v, &s->padding[TOP], &s->padding[BOTTOM]); break;
    case C_inset_inline: two(l, v, &s->inset[LEFT], &s->inset[RIGHT]); break;
    case C_inset_block: two(l, v, &s->inset[TOP], &s->inset[BOTTOM]); break;
    case C_margin_inline_start: set(l, C_margin_left, v, v); break;
    case C_margin_inline_end: set(l, C_margin_right, v, v); break;
    case C_margin_block_start: set(l, C_margin_top, v, v); break;
    case C_margin_block_end: set(l, C_margin_bottom, v, v); break;
    case C_padding_inline_start: set(l, C_padding_left, v, v); break;
    case C_padding_inline_end: set(l, C_padding_right, v, v); break;
    case C_padding_block_start: set(l, C_padding_top, v, v); break;
    case C_padding_block_end: set(l, C_padding_bottom, v, v); break;
    case C_inset_inline_start: set(l, C_left, v, v); break;
    case C_inset_inline_end: set(l, C_right, v, v); break;
    case C_inset_block_start: set(l, C_top, v, v); break;
    case C_inset_block_end: set(l, C_bottom, v, v); break;
    case C_border: border(l, v, 0, 3); break;
    case C_border_top: case C_border_right: case C_border_bottom: case C_border_left: border(l, v, prop - C_border_top, prop - C_border_top); break;
    case C_border_color: case C_border_width: case C_border_style: {
        struct str p[4];
        int count = 0;
        while (v.n && count < 4) p[count++] = word(&v);
        if (!count) break;
        if (count < 2) p[1] = p[0];
        if (count < 3) p[2] = p[0];
        if (count < 4) p[3] = p[1];
        for (int k = 0; k < 4; k++) set(l, (prop == C_border_color ? C_border_top_color : prop == C_border_width ? C_border_top_width : C_border_top_style) + k, p[k], p[k]);
        break;
    }
    case C_border_top_color: case C_border_right_color: case C_border_bottom_color: case C_border_left_color: color_of(l, v, &s->border_color[prop - C_border_top_color]); break;
    case C_border_top_width: case C_border_right_width: case C_border_bottom_width: case C_border_left_width: border_width(l, v, &s->border[prop - C_border_top_width]); break;
    case C_border_top_style: case C_border_right_style: case C_border_bottom_style: case C_border_left_style: {
        int k = prop - C_border_top_style;
        i = border_style(v);
        if (i < 0) break;
        if (i && !s->border_style[k] && !s->border[k]) { s->border[k] = 3; s->border_color[k] = s->color; }
        s->border_style[k] = i;
        break;
    }
    case C_border_radius: if (length(word(&v), &l->u, &x) && x.kind == L_SET) { float r = x.px + x.pct * 2; s->radius = r < 0 ? 0 : r > 250 ? 250 : (int)r; } break;
    case C_border_collapse: s->collapse = web_is(v, "collapse"); break;
    case C_border_spacing: if (length(word(&v), &l->u, &x) && x.kind == L_SET) s->spacing = x.px < 0 ? 0 : x.px > 100 ? 100 : x.px; break;
    case C_width: case C_inline_size: if (length(v, &l->u, &x)) s->width = x; break;
    case C_height: case C_block_size: if (length(v, &l->u, &x)) s->height = x; break;
    case C_min_width: if (length(v, &l->u, &x)) s->min_w = x; break;
    case C_max_width: case C_max_inline_size: if (length(v, &l->u, &x)) s->max_w = x; break;
    case C_min_height: if (length(v, &l->u, &x)) s->min_h = x; break;
    case C_max_height: if (length(v, &l->u, &x)) s->max_h = x; break;
    case C_display: {
        static const char *const names[] = { "inline", "none", "block", "inline-block", "flex", "inline-flex", "grid", "inline-grid", "table", "inline-table", "table-row", "table-row-group",
            "table-cell", "table-caption", "table-column", "list-item", "contents", "flow-root", "table-header-group", "table-footer-group", "-webkit-box", "-webkit-flex", "-ms-flexbox",
            "table-column-group", "-ms-grid", "ruby", "ruby-text", "-webkit-inline-box", "inline-list-item", NULL };
        static const uint8_t is[] = { D_INLINE, D_NONE, D_BLOCK, D_INLINE_BLOCK, D_FLEX, D_INLINE_FLEX, D_GRID, D_INLINE_GRID, D_TABLE, D_INLINE_TABLE, D_ROW, D_ROW_GROUP, D_CELL, D_CAPTION,
            D_COLUMN, D_ITEM, D_CONTENTS, D_FLOW_ROOT, D_ROW_GROUP, D_ROW_GROUP, D_FLEX, D_FLEX, D_FLEX, D_COLUMN, D_BLOCK, D_INLINE, D_NONE, D_INLINE_FLEX, D_INLINE };
        i = choice(v, names);
        if (i >= 0) { s->display = is[i]; if (i == 20) s->column = s->column | 2; else s->column &= 1; }     /* -webkit-box: only for line-clamp, see finish */
        break;
    }
    case C__webkit_box_orient: s->column = (s->column & 2) | (web_is(v, "vertical") ? 5 : 0) | (s->column & 1); break;
    case C_float: s->side = web_is(v, "left") || web_is(v, "inline-start") ? 1 : web_is(v, "right") || web_is(v, "inline-end") ? 2 : 0; break;
    case C_clear: s->clear = web_is(v, "left") ? 1 : web_is(v, "right") ? 2 : web_is(v, "both") ? 3 : 0; break;
    case C_position: s->position = web_is(v, "relative") || web_is(v, "sticky") ? P_RELATIVE : web_is(v, "absolute") ? P_ABSOLUTE : web_is(v, "fixed") ? P_FIXED : P_STATIC; break;
    case C_visibility: s->invisible = web_is(v, "hidden") || web_is(v, "collapse"); break;
    case C_opacity: if (number(&v, &n)) { if (n < 0.02f) s->invisible = true; } break;
    case C_text_align: {
        static const char *const names[] = { "left", "center", "right", "start", "end", "justify", "-webkit-center", "-webkit-left", "-webkit-right", "-webkit-match-parent", NULL };
        static const uint8_t is[] = { AL_START, AL_CENTER, AL_END, AL_START, AL_END, AL_START, AL_CENTER, AL_START, AL_END };
        i = choice(v, names);
        if (i >= 0 && i < 9) s->align = is[i];
        break;
    }
    case C_white_space: {
        static const char *const names[] = { "normal", "nowrap", "pre", "pre-wrap", "pre-line", "break-spaces", NULL };
        i = choice(v, names);
        if (i >= 0) s->white = i == 5 ? WS_PRE_WRAP : i;
        break;
    }
    case C_text_transform: s->caps = web_is(v, "uppercase") ? CASE_UPPER : web_is(v, "lowercase") ? CASE_LOWER : web_is(v, "capitalize") ? CASE_FIRST : CASE_NONE; break;
    case C_text_decoration: case C_text_decoration_line: s->underline = has(v, "underline"); s->strike = has(v, "line-through"); break;
    case C_text_indent: if (length(v, &l->u, &x) && x.kind == L_SET) s->indent = x.px; break;
    case C_text_overflow: s->ellipsis = web_is(v, "ellipsis"); break;
    case C_font: font(l, v); break;
    case C_font_size: if (font_size(l, v)) l->u.em = s->size; break;
    case C_font_weight: weight(s, l->parent, v); break;
    case C_font_style: s->italic = begins(v, "italic") || begins(v, "oblique"); break;
    case C_font_family: families(s, v); break;
    case C_line_height: line_height(l, v); break;
    case C_list_style: case C_list_style_type: {
        static const char *const names[] = { "disc", "circle", "square", "none", "decimal", "lower-alpha", "upper-alpha", "lower-roman", "upper-roman", "lower-latin", "upper-latin", "decimal-leading-zero", NULL };
        static const uint8_t is[] = { LIST_DISC, LIST_CIRCLE, LIST_SQUARE, LIST_NONE, LIST_DECIMAL, LIST_ALPHA, LIST_UPPER_ALPHA, LIST_ROMAN, LIST_UPPER_ROMAN, LIST_ALPHA, LIST_UPPER_ALPHA, LIST_DECIMAL };
        while (v.n) { i = choice(word(&v), names); if (i >= 0) s->list = is[i]; }
        break;
    }
    case C_overflow: { struct str first = word(&v); if (v.n) first = v; s->clip = web_is(first, "hidden") || web_is(first, "clip") ? 1 : web_is(first, "auto") || web_is(first, "scroll") ? 2 : 0; break; }
    case C_overflow_x: if (!s->clip) s->clip = web_is(v, "hidden") || web_is(v, "clip") ? 1 : web_is(v, "auto") || web_is(v, "scroll") ? 2 : 0; break;
    case C_overflow_y: s->clip = web_is(v, "hidden") || web_is(v, "clip") ? 1 : web_is(v, "auto") || web_is(v, "scroll") ? 2 : 0; break;
    case C_box_sizing: s->border_box = web_is(v, "border-box"); break;
    case C_vertical_align: {
        static const char *const names[] = { "baseline", "middle", "top", "bottom", "sub", "super", "text-top", "text-bottom", NULL };
        i = choice(v, names);
        if (i >= 0) s->valign = i > 5 ? i - 4 : i;
        break;
    }
    case C_object_fit: s->fit = web_is(v, "cover") ? FIT_COVER : web_is(v, "contain") || web_is(v, "scale-down") || web_is(v, "none") ? FIT_CONTAIN : FIT_FILL; break;
    case C_flex: {
        float nums[2];
        int count = 0;
        struct len basis = { .kind = L_SET };
        bool given = false;
        if (web_is(v, "none")) { s->grow = s->shrink = 0; s->basis = (struct len){ 0 }; break; }
        if (web_is(v, "auto")) { s->grow = s->shrink = 1; s->basis = (struct len){ 0 }; break; }
        while (v.n) {
            struct str one = word(&v);
            if (count < 2 && !given && only_number(one, &n)) nums[count++] = n < 0 ? 0 : n;
            else if (length(one, &l->u, &x)) { basis = x; given = true; }
            else return;
        }
        if (!count && !given) break;
        s->grow = count ? nums[0] : 1;
        s->shrink = count > 1 ? nums[1] : 1;
        s->basis = basis;
        break;
    }
    case C_flex_basis: if (length(v, &l->u, &x)) s->basis = x; break;
    case C_flex_grow: if (only_number(v, &n)) s->grow = n < 0 ? 0 : n; break;
    case C_flex_shrink: if (only_number(v, &n)) s->shrink = n < 0 ? 0 : n; break;
    case C_flex_direction: s->column = begins(v, "column"); s->reverse = has(v, "reverse"); break;
    case C_flex_wrap: s->wrap = begins(v, "wrap"); break;
    case C_flex_flow: while (v.n) { struct str one = word(&v); set(l, has(one, "wrap") ? C_flex_wrap : C_flex_direction, one, one); } break;
    case C_gap: case C_grid_gap: two(l, v, &s->gap_y, &s->gap_x); break;
    case C_column_gap: case C_grid_column_gap: if (length(v, &l->u, &x)) s->gap_x = x; break;
    case C_row_gap: case C_grid_row_gap: if (length(v, &l->u, &x)) s->gap_y = x; break;
    case C_justify_content: if ((i = alignment(v)) >= 0) s->justify = i == AL_STRETCH ? AL_START : i; break;
    case C_justify_items: if ((i = alignment(v)) >= 0) s->justify_items = i; break;
    case C_justify_self: if ((i = alignment(v)) >= 0) s->justify_self = i; break;
    case C_align_items: if ((i = alignment(v)) >= 0) s->items = i; break;
    case C_align_self: if ((i = alignment(v)) >= 0) s->self = i; break;
    case C_place_content: word(&v); if (v.n) set(l, C_justify_content, v, v); break;
    case C_place_items: { struct str one = word(&v); if ((i = alignment(one)) >= 0) s->items = i; if (v.n) i = alignment(v); if (i >= 0) s->justify_items = i; break; }
    case C_place_self: { struct str one = word(&v); if ((i = alignment(one)) >= 0) s->self = i; if (v.n) i = alignment(v); if (i >= 0) s->justify_self = i; break; }
    case C_order: if (only_number(v, &n)) s->order = limit(n, 10000); break;
    case C_grid_template_columns: s->columns = tracks(l, v); break;
    case C_grid_template_rows: s->rows = tracks(l, v); break;
    case C_grid_auto_rows: s->auto_rows = tracks(l, v); break;
    case C_grid_template_areas: s->areas = areas(l, v); break;
    case C_grid_auto_flow: s->flow_column = begins(v, "column"); break;
    case C_grid: case C_grid_template: {
        struct str rows = piece(&v, '/');
        if (memchr(rows.p, '"', rows.n) || memchr(rows.p, '\'', rows.n)) s->areas = areas(l, rows);
        else if (!has(rows, "auto-flow")) s->rows = tracks(l, rows);
        if (v.n) s->columns = tracks(l, v);
        break;
    }
    case C_grid_area: {
        struct line p[4] = { 0 };
        int count = 0;
        while (v.n && count < 4) p[count++] = grid_line(piece(&v, '/'));
        if (count == 1) for (int k = 1; k < 4; k++) p[k].name = p[0].name;
        memcpy(s->place, p, sizeof p);
        break;
    }
    case C_grid_column: case C_grid_row: {
        int k = prop == C_grid_column;
        struct str first = piece(&v, '/');
        s->place[k] = grid_line(first);
        s->place[k + 2] = v.n ? grid_line(v) : (struct line){ .name = s->place[k].name };
        break;
    }
    case C_fill: if (color_of(l, v, &c) && (c >> 24)) s->fill = 0xFF000000 | c; break;
    case C_z_index: if (only_number(v, &n)) s->under = n < 0; break;
    case C_grid_row_start: s->place[0] = grid_line(v); break;
    case C_grid_column_start: s->place[1] = grid_line(v); break;
    case C_grid_row_end: s->place[2] = grid_line(v); break;
    case C_grid_column_end: s->place[3] = grid_line(v); break;
    case C_content: s->has_content = !web_is(v, "none") && !web_is(v, "normal"); s->content = s->has_content ? content(l, v) : (struct str){ 0 }; break;
    case C_clip: case C_clip_path: {
        struct str in = inside(v);
        if (begins(v, "rect(")) {
            float a = 0, b = 0;
            struct str t = in;
            number(&t, &a);
            while (t.n && *t.p != ',' && !space(*t.p)) t.p++, t.n--;
            while (t.n && (*t.p == ',' || space(*t.p))) t.p++, t.n--;
            if (number(&t, &b) && a < 2 && b < 2) s->invisible = true;
        } else if (begins(v, "inset(")) { float a; if (number(&in, &a) && a >= 50) s->invisible = true; }
        break;
    }
    case C_transform: case C_translate: {
        s->shift_x = s->shift_y = s->shift_x_pct = s->shift_y_pct = 0;
        while (v.n) {
            struct str f = prop == C_translate ? v : word(&v), in = inside(f);
            bool x_only = begins(f, "translatex("), y_only = begins(f, "translatey(");
            struct len a, b = { 0 };
            if (prop == C_translate) { in = f; v.n = 0; }
            if (begins(f, "scale(0") && !memchr(f.p, '.', f.n)) s->invisible = true;
            if (!x_only && !y_only && !begins(f, "translate(") && !begins(f, "translate3d(") && prop != C_translate) continue;
            struct str one = prop == C_translate ? word(&in) : piece(&in, ',');
            if (!length(one, &l->u, &a)) continue;
            if (in.n && !x_only && !y_only) { one = prop == C_translate ? word(&in) : piece(&in, ','); length(one, &l->u, &b); }
            if (y_only) b = a, a = (struct len){ 0 };
            s->shift_x += a.px; s->shift_x_pct += a.pct; s->shift_y += b.px; s->shift_y_pct += b.pct;
        }
        break;
    }
    case C_aspect_ratio: {
        if (begins(v, "auto ")) word(&v);
        struct str one = piece(&v, '/');
        float a, b = 1;
        if (only_number(one, &a) && (!v.n || only_number(v, &b)) && a > 0 && b > 0) s->ratio = limit(a / b, 1000);
        break;
    }
    case C_mask: case C_mask_image: case C__webkit_mask: case C__webkit_mask_image: if (has(v, "url(")) s->has_back = 2; break;    /* the color of a picture, not of a surface */
    case C__webkit_line_clamp: case C_line_clamp: if (only_number(v, &n)) s->lines = n < 1 ? 0 : n > 1000 ? 0 : (int)n; break;
    }
}

/* What follows from several properties together. */
static void finish(struct look *l) {
    struct style *s = l->s;
    bool picture = s->has_back == 2;
    s->has_back = 0;
    if (s->paint && (s->paint_color >> 24) && !picture) {
        s->back = web_mix(s->paint_color, s->back);     /* paint_color stays as it is, for what is behind it may be a picture */
        s->has_back = 1;
        s->over = false;
    }
    if (picture) s->image.n = 0;
    if (s->image.n) s->over = true;
    for (int i = 0; i < 4; i++) {
        if (!s->border_style[i] || !(s->border_color[i] >> 24)) { if (!s->border_style[i]) s->border[i] = 0; s->border_color[i] = s->border_color[i] >> 24 ? s->border_color[i] : s->back; }
        else s->border_color[i] = web_mix(s->border_color[i], l->parent->back);
    }
    if ((s->column & 2) && s->lines) s->display = D_BLOCK;      /* display: -webkit-box, with -webkit-line-clamp */
    s->column = s->column & 6 ? (s->column & 4) != 0 : s->column;
    if (s->position == P_ABSOLUTE || s->position == P_FIXED || s->side) {
        if (s->position >= P_ABSOLUTE) s->side = 0;
        static const uint8_t blocks[] = { [D_INLINE] = D_BLOCK, [D_INLINE_BLOCK] = D_BLOCK, [D_INLINE_FLEX] = D_FLEX, [D_INLINE_GRID] = D_GRID, [D_INLINE_TABLE] = D_TABLE,
                                          [D_ROW] = D_BLOCK, [D_ROW_GROUP] = D_BLOCK, [D_CELL] = D_BLOCK, [D_CAPTION] = D_BLOCK };
        if (s->display < sizeof blocks && blocks[s->display]) s->display = blocks[s->display];
    }
}

static float light(uint32_t c) { return ((c >> 16 & 255) * 0.2126f + (c >> 8 & 255) * 0.7152f + (c & 255) * 0.0722f) / 255; }
static void readable(struct style *s) {             /* if it could hardly be read, black or white */
    s->color = web_mix(s->color, s->back);
    float a = light(s->color), b = light(s->back);
    a *= a;
    b *= b;
    if (!s->over && ((a > b ? a : b) + 0.05f) / ((a > b ? b : a) + 0.05f) < 1.45f) s->color = b > 0.18f ? 0xFF202428 : 0xFFFFFFFF;
}

struct match { struct rule *rule; };
static int order(const struct rule *a, const struct rule *b) {
    if (a->origin != b->origin) return a->origin < b->origin ? -1 : 1;
    if (a->selector->weight != b->selector->weight) return a->selector->weight < b->selector->weight ? -1 : 1;
    return a->order < b->order ? -1 : 1;
}
enum { MAX_FOUND = 512 };
static int collect(struct web *w, const struct node *e, int pseudo, struct rule **found, bool *others) {
    struct rules *r = w->rules;
    int count = 0;
    const struct classes *c = classes_of(w, e);
    struct classes own = *c;
    struct str id = web_get(e, A_id);
    int keys[27], n = 0;
    keys[n++] = 0;
    keys[n++] = e->tag;
    if (id.n) { int k = web_find_name(w, id.p, id.n); if (k && k != e->tag) keys[n++] = k; }
    for (int i = 0; i < own.count; i++) {
        bool again = !own.names[i];
        for (int k = 1; k < n; k++) again |= keys[k] == own.names[i];
        if (!again && n < 27) keys[n++] = own.names[i];
    }
    for (int i = 0; i < n; i++)
        for (struct rule *x = keys[i] ? r->by_name[keys[i]] : r->any; x; x = x->next) {
            if (x->pseudo != pseudo) { *others |= x->pseudo; continue; }
            r->steps = 0;
            if (!fits(w, x->selector, x->selector->count - 1, e) || count == MAX_FOUND) continue;
            int at = count++;                   /* they are nearly in order from the back */
            while (at && order(found[at - 1], x) > 0) { found[at] = found[at - 1]; at--; }
            found[at] = x;
        }
    return count;
}

static void apply(struct look *l, struct decl *d) {
    struct str v = d->value;
    if (d->var) {
        int budget = 300;
        if (!substitute(l->w, v, l->s->vars, &v, 0, &budget) || !v.n) return;
    }
    set(l, d->prop, v, d->name);
}

static void hints(struct look *l, const struct node *e) {
    struct style *s = l->s;
    const struct str *a;
    uint32_t c;
    int n;
    if (e->tag == T_img) return;                /* those are its size: see weblayout.c */
    if ((a = web_attr(e, A_bgcolor)) && web_color(*a, &c)) { s->paint = 1; s->paint_color = c; }
    if (e->tag == T_body && (a = web_attr(e, A_text)) && web_color(*a, &c)) s->color = c;
    if (e->tag == T_font) {
        if ((a = web_attr(e, A_color)) && web_color(*a, &c)) s->color = c;
        else if (a && a->n == 6) {              /* without the # */
            char buf[7] = "#";
            memcpy(buf + 1, a->p, 6);
            if (web_color((struct str){ buf, 7 }, &c)) s->color = c;
        }
        if ((a = web_attr(e, A_size)) && a->n) {
            static const uint8_t sizes[] = { 10, 13, 16, 18, 24, 32, 48 };
            n = web_int(*a, 3);
            if (*a->p == '+' || *a->p == '-') { struct str t = *a; if (*t.p == '+') t.p++, t.n--; n = 3 + web_int(t, 0); }
            s->size = sizes[n < 1 ? 0 : n > 7 ? 6 : n - 1];
        }
        if ((a = web_attr(e, A_face))) families(s, *a);
    }
    bool cell = e->tag == T_td || e->tag == T_th;
    if ((e->tag == T_table || cell || e->tag == T_hr || e->tag == T_col)) {
        if ((a = web_attr(e, A_width)) && a->n) {
            struct str t = *a;
            float v;
            if (number(&t, &v) && v > 0) s->width = t.n && *t.p == '%' ? (struct len){ 0, v, L_SET } : (struct len){ v, 0, L_SET };
        }
        if ((a = web_attr(e, A_height)) && cell && (n = web_int(*a, 0)) > 0) s->height = (struct len){ n, 0, L_SET };
    }
    if (e->tag == T_table) {
        if ((a = web_attr(e, A_cellspacing))) s->spacing = web_int(*a, 2) < 0 ? 0 : web_int(*a, 2) > 100 ? 100 : web_int(*a, 2);
        if ((a = web_attr(e, A_border)) && web_int(*a, a->n ? 0 : 1) > 0)
            for (int i = 0; i < 4; i++) { s->border[i] = 1; s->border_style[i] = 1; s->border_color[i] = 0xFFA0A8B4; }
    }
    if (cell) {
        const struct node *t = e->parent;
        while (t && t->tag != T_table) t = t->parent;
        if (t && (a = web_attr(t, A_cellpadding))) { n = web_int(*a, 1); n = n < 0 ? 0 : n > 100 ? 100 : n; for (int i = 0; i < 4; i++) s->padding[i].px = n; }
        if (t && (a = web_attr(t, A_border)) && web_int(*a, a->n ? 0 : 1) > 0) for (int i = 0; i < 4; i++) { s->border[i] = 1; s->border_style[i] = 1; s->border_color[i] = 0xFFA0A8B4; }
        if (web_attr(e, A_nowrap)) s->white = WS_NOWRAP;
    }
    if ((a = web_attr(e, A_align))) {
        int al = web_is(*a, "center") || web_is(*a, "middle") ? AL_CENTER : web_is(*a, "right") ? AL_END : web_is(*a, "left") || web_is(*a, "justify") ? AL_START : -1;
        if (e->tag == T_table) { if (al == AL_CENTER) s->margin[LEFT].kind = s->margin[RIGHT].kind = L_AUTO; else if (al >= 0) s->side = al == AL_END ? 2 : 1; }
        else if (al >= 0) s->align = al;
    }
    if ((a = web_attr(e, A_valign)) && (cell || e->tag == T_tr)) s->valign = web_is(*a, "top") ? VA_TOP : web_is(*a, "bottom") ? VA_BOTTOM : VA_MIDDLE;
}

static struct style *compute(struct web *w, const struct node *e, const struct style *parent, struct rule **found, int count, struct str own, bool pseudo) {
    struct style *s = web_alloc(w, sizeof *s);
    w->styles++;
    *s = plain_style();
#define KEEP(f) s->f = parent->f
    KEEP(fill); KEEP(color); KEEP(back); KEEP(size); KEEP(line); KEEP(line_px); KEEP(bold); KEEP(italic); KEEP(underline); KEEP(strike); KEEP(invisible); KEEP(over); KEEP(family); KEEP(align);
    KEEP(white); KEEP(caps); KEEP(list); KEEP(collapse); KEEP(indent); KEEP(spacing); KEEP(vars);
    struct look l = { w, s, parent, { parent->size, w->rules->rem, w->width, w->height } };
    struct block_of inline_ = { .text = own };
    if (own.n) read_block(w, &inline_);
    bool scope = false;
    for (int strong = 0; strong < 2; strong++)
        for (int i = 0; i <= count; i++) {
            struct block_of *b = i < count ? found[i]->block : &inline_;
            if (!b->read) read_block(w, b);
            for (int k = 0; k < b->count; k++) {
                struct decl *d = &b->decls[k];
                if (d->prop != C_VARIABLE || d->important != strong) continue;
                if (!scope) { struct scope *n = web_alloc(w, sizeof *n); n->outer = s->vars; s->vars = n; scope = true; }
                uint32_t h = prop_hash(d->name.p, d->name.n) & 31;
                struct variable *v = s->vars->slots[h];
                while (v && !same(v->name, d->name)) v = v->next;
                if (!v) { v = web_alloc(w, sizeof *v); v->name = d->name; v->next = s->vars->slots[h]; s->vars->slots[h] = v; }
                v->value = d->value;
            }
        }
    for (int round = 0; round < 3; round++) {           /* 0: the size of the letters and the color, on which the others depend */
        int origin = 0;
        for (int i = 0; i <= count; i++) {
            if (round < 2 && !origin && (i == count || found[i]->origin)) {
                origin = 1;                             /* what attributes say goes between the rules of the browser and those of the page */
                if (!pseudo && round == 0) { hints(&l, e); l.u.em = s->size; }
                else if (!pseudo) { typeof(s->size) size = s->size; uint32_t color = s->color; hints(&l, e); s->size = size; s->color = color; }
            }
            struct block_of *b = i < count ? found[i]->block : &inline_;
            for (int k = 0; k < b->count; k++) {
                struct decl *d = &b->decls[k];
                if (d->prop == C_VARIABLE) continue;
                bool first = d->prop == C_font || d->prop == C_font_size || d->prop == C_color;
                if (round == 2 ? d->important : !d->important && first == !round) apply(&l, d);
            }
        }
    }
    finish(&l);
    if (!pseudo && e->tag == T_input && web_is(web_get(e, A_type), "hidden")) s->display = D_NONE;     /* whatever the page says */
    else if (!pseudo && (e->tag == T_input || e->tag == T_select)) {       /* their label is no element that flex, grid or a table could place */
        if (s->display == D_FLEX || s->display == D_GRID || s->display == D_TABLE) s->display = D_BLOCK;
        else if (s->display == D_INLINE_FLEX || s->display == D_INLINE_GRID || s->display == D_INLINE_TABLE) s->display = D_INLINE_BLOCK;
    }
    return s;
}

static void style_node(struct web *w, struct node *e, const struct style *parent) {
    struct rules *r = w->rules;
    struct rule *found[MAX_FOUND];
    bool others = false;
    int count = collect(w, e, 0, found, &others);
    struct str own = w->plain ? (struct str){ 0 } : web_get(e, T_style);
    bool alike = e->tag != T_font && e->tag != T_body;      /* whether hints() has nothing to say */
    for (int i = 0; i < e->attr_count && alike; i++) {
        static const int all[] = { A_bgcolor, A_align, A_valign, A_width, A_height, A_nowrap, A_cellspacing, A_border };
        for (int k = 0; k < 8; k++) alike &= e->attrs[i].name != all[k] || e->tag == T_img || e->tag == T_svg;
    }
    if (alike && (e->tag == T_td || e->tag == T_th)) {
        const struct node *t = e->parent;
        while (t && t->tag != T_table) t = t->parent;
        alike = !t || (!web_attr(t, A_cellpadding) && !web_attr(t, A_border));
    }
    uint32_t h = (uint32_t)(uintptr_t)parent * 31 + count;
    for (int i = 0; i < count; i++) h = (h ^ found[i]->order) * 16777619u;
    if (own.n) h = (h ^ prop_hash(own.p, own.n)) * 16777619u;
    struct kept **slot = &r->kept[(h ^ h >> 12) & 1023];
    struct style *s = NULL;
    struct kept *same_as = NULL;
    if (alike)
        for (struct kept *k = *slot; k && !s; k = k->next)
            if (k->hash == h && k->parent == parent && k->count == count && same(k->own, own) && (!count || !memcmp(k->rules, found, count * sizeof *found))) { s = k->style; same_as = k; }
    if (!s) {
        s = compute(w, e, parent, found, count, own, false);
        if (!e->parent && s->size > 0) r->rem = s->size;
        if (alike) {
            struct kept *k = web_alloc(w, sizeof *k + count * sizeof *found);
            *k = (struct kept){ .next = *slot, .parent = (struct style *)parent, .style = s, .hash = h, .count = count, .own = own };
            memcpy(k->rules, found, count * sizeof *found);
            *slot = same_as = k;
        }
    }
    if (others)
        for (int pseudo = 1; pseudo < 3; pseudo++) {
            bool no = false;
            count = collect(w, e, pseudo, found, &no);
            if (!count) continue;
            /* the same for all with this style, if it is by the same rules: nearly always, but not after :not(:first-child) */
            struct style *p = same_as ? same_as->pseudo[pseudo - 1] : NULL;
            uint32_t by = count;
            for (int i = 0; i < count; i++) by = by * 31 + found[i]->order + 1;
            if (!p || p->made_by != by) {
                p = compute(w, e, s, found, count, (struct str){ 0 }, true);
                p->made_by = by;
                if (same_as) same_as->pseudo[pseudo - 1] = p;
                readable(p);
            }
            if (!p->has_content || p->display == D_NONE) continue;
            struct node *in = e->extra[pseudo - 1] = web_alloc(w, sizeof *in), *text = in->first = in->last = web_alloc(w, sizeof *text);
            w->extras += 1;
            in->tag = T_span;
            in->style = p;
            in->parent = e;
            in->depth = e->depth + 1;
            in->number = text->number = e->number;
            in->at = text->at = e->at;
            in->least = in->most = text->least = text->most = -1;
            text->parent = in;
            text->text = p->content;
        }
    e->style = s;
}

static const char browser_sheet[] =
    "html,body,div,article,aside,section,header,footer,main,nav,address,blockquote,center,dl,dt,dd,fieldset,figure,figcaption,form,h1,h2,h3,h4,h5,h6,hr,ul,ol,menu,dir,p,pre,xmp,listing,"
    "legend,details,summary,dialog,hgroup,search,optgroup,option{display:block}"
    "body{margin:8px}p,dl,blockquote,figure,pre,ul,ol,menu,dir,xmp,listing{margin:1em 0}blockquote,figure{margin-left:40px;margin-right:40px}"
    "h1{font-size:2em;margin:.67em 0}h2{font-size:1.5em;margin:.83em 0}h3{font-size:1.17em;margin:1em 0}h4{margin:1.33em 0}h5{font-size:.83em;margin:1.67em 0}h6{font-size:.67em;margin:2.33em 0}"
    "h1,h2,h3,h4,h5,h6,b,strong,th,dt,legend{font-weight:bold}i,em,cite,var,dfn,address{font-style:italic}code,kbd,samp,tt,pre,xmp,listing{font-family:monospace;font-size:.88em}"
    "pre,xmp,listing{white-space:pre}pre code,pre samp,pre kbd,pre tt{font-size:1em}pre{overflow:auto}"
    "small,sub,sup{font-size:.83em}big{font-size:1.2em}sub{vertical-align:sub}sup{vertical-align:super}u,ins{text-decoration:underline}s,strike,del{text-decoration:line-through}"
    "mark{background:#fff2a8;color:#202428}a[href]{color:#1a4fc0;text-decoration:underline}center{text-align:center}nobr{white-space:nowrap}"
    "ul,ol,menu,dir{padding-left:40px;list-style:disc}ol{list-style:decimal}ul ul,ol ul{list-style:circle;margin:0}ul ol,ol ol{margin:0}li{display:list-item}dd{margin-left:40px}"
    "hr{border-top:1px solid #a0a8b4;margin:.5em 0}table{display:table;text-align:left;border-spacing:2px}tr{display:table-row}thead,tbody,tfoot{display:table-row-group}td,th{display:table-cell;padding:1px}"
    "th{text-align:center}caption{display:table-caption;text-align:center}colgroup,col{display:table-column}fieldset{border:1px solid #a0a8b4;padding:.35em .75em .6em;margin:0 2px}"
    "img,svg,video,canvas,iframe{display:inline-block}area,base,datalist,param,script,style,template,title,track,source,noembed,map,rp,dialog:not([open]),[hidden]{display:none}"
    "details:not([open])>:not(summary){display:none}summary{font-weight:bold}"
    "input,button,select,textarea{display:inline-block;color:#202428;font-size:13.3px;text-align:left;font-weight:normal;font-style:normal;text-transform:none;line-height:normal;white-space:normal}"
    "button,input[type=submit],input[type=button],input[type=reset],select{background:#e4e7eb;border:1px solid #8890a0;padding:4px 10px;text-align:center;white-space:pre;border-radius:3px}"
    "select{background:#fff;text-align:left}input[type=hidden]{display:none}input[type=checkbox],input[type=radio]{margin:3px}textarea{white-space:pre-wrap}";

static void find_root_size(struct web *w) {
    struct style plain = plain_style();
    w->rules->rem = 16;
    style_node(w, w->root, &plain);             /* once only for the size that rem means */
}

void web_style(struct web *w) {
    struct rules *r = w->rules = web_alloc(w, sizeof *r);
    r->names = w->name_count;
    r->by_name = web_alloc(w, r->names * sizeof *r->by_name);
    read_rules(w, browser_sheet, browser_sheet + sizeof browser_sheet - 1, 0, 0, (struct str){ 0 });
    if (!w->plain)
        for (int i = 0; i < w->sheet_count; i++) {
            struct sheet *s = &w->sheets[i];
            if (!s->there || s->off || !web_condition(w, s->media)) continue;
            bool in = true;
            for (int k = s->from; k >= 0; k = w->sheets[k].from) in &= web_condition(w, w->sheets[k].media);
            if (in) read_rules(w, s->data.p, s->data.p + s->data.n, 1, 0, (struct str){ 0 });
        }
    find_root_size(w);
    memset(r->kept, 0, sizeof r->kept);
    struct style plain = plain_style();
    w->most_steps = MAX_STEPS;
    for (int i = 0; i < w->node_count; i++) {
        struct node *e = w->nodes[i];
        e->style = NULL;
        e->extra[0] = e->extra[1] = NULL;
        e->least = e->most = -1;
    }
    for (int i = 0; i < w->order_count; i++) {
        struct node *e = w->order[i];           /* those around it come before it */
        if (!e->tag || (e->parent && !e->parent->style)) continue;
        if (e->tag == T_head || e->tag == T_link || e->tag == T_meta || (e->tag == T_noscript && w->scripting)) continue;
        web_tick(w);
        style_node(w, e, e->parent ? e->parent->style : &plain);
        /* what isn't shown needs no more; pictures that JavaScript would show when they are there, are shown */
        if (e->tag == T_img && e->style->invisible && !e->parent->style->invisible && (web_attr(e, A_data_src) || web_attr(e, A_data_original) || web_attr(e, A_data_srcset) || web_attr(e, A_data_lazy_src)
            || web_is(web_get(e, web_attribute_name(w, "loading", 7)), "lazy"))) {
            struct style *copy = web_alloc(w, sizeof *copy);
            *copy = *e->style;
            copy->invisible = false;
            e->style = copy;
        }
        if (e->style->display == D_NONE) e->style = NULL;
    }
    /* the colors of texts, when all that depends on them is known */
    for (int i = 0; i < w->order_count; i++) {
        struct style *s = w->order[i]->style;
        if (s && s->paint != 2) { s->paint = 2; readable(s); }
    }
}

/* ---- questions of scripts ---- */
int web_select(struct web *w, struct str s, struct node *root, struct node *only, struct node **out, int most) {
    enum { AT_ONCE = 40, LONG = 2000000 };
    struct rules *was = w->rules;
    if (!w->asking) w->asking = web_alloc(w, sizeof *w->asking);
    struct rules *r = w->rules = w->asking;
    struct selector *all[AT_ONCE];
    int count = 0, found = 0;
    bool wrong = false;
    memset(r->seen, 0, sizeof r->seen);
    r->steps = 0;
    w->most_steps = LONG;
    w->arena = 3;
    while (s.n && count < AT_ONCE) {
        bool hopeless = false;
        struct str one = piece(&s, ',');
        struct selector *now = read_selector(w, one, 0, &hopeless);
        if (now) all[count++] = now;
        else wrong |= !hopeless && !memchr(one.p, ':', one.n);      /* a : that isn't known only fits nothing */
    }
    if (only) for (int i = 0; i < count && !found; i++) found = fits(w, all[i], all[i]->count - 1, only);
    else for (struct node *e = count ? root->first : NULL; e;) {
        if (e->tag) {
            web_tick(w);
            for (int i = 0; i < count; i++)
                if (fits(w, all[i], all[i]->count - 1, e)) { out[found++] = e; break; }
            if (found >= most) break;
            if (e->first) { e = e->first; continue; }
        }
        while (e != root && !e->next) e = e->parent;
        e = e == root ? NULL : e->next;
    }
    w->arena = 0;
    w->rules = was;
    return wrong && !count ? -1 : found;
}

static struct str print_px(char *buf, int size, float v) {
    int whole = v < 0 ? v - 0.5f : v + 0.5f;
    return (struct str){ buf, snprintf(buf, size, "%dpx", whole) };
}
static struct str print_color(char *buf, int size, uint32_t c) {
    int a = c >> 24;
    if (a == 255) return (struct str){ buf, snprintf(buf, size, "rgb(%d, %d, %d)", (int)(c >> 16 & 255), (int)(c >> 8 & 255), (int)(c & 255)) };
    return (struct str){ buf, snprintf(buf, size, "rgba(%d, %d, %d, %d.%02d)", (int)(c >> 16 & 255), (int)(c >> 8 & 255), (int)(c & 255), 0, a * 100 / 255) };
}
#define WORD(s) ((struct str){ s, sizeof s - 1 })
struct str web_look(struct web *w, const struct node *e, struct str name, char *buf, int size) {
    const struct style *s = e->style;
    (void)w;
    if (web_is(name, "display")) {
        static const char *const names[] = { "inline", "none", "block", "inline-block", "flex", "inline-flex", "grid", "inline-grid", "table", "inline-table", "table-row", "table-row-group",
                                             "table-cell", "table-caption", "table-column", "list-item", "contents", "flow-root" };
        const char *is = names[s ? s->display : D_NONE];
        return (struct str){ is, strlen(is) };
    }
    if (!s) return (struct str){ "", 0 };
    if (name.n > 2 && name.p[0] == '-' && name.p[1] == '-') { struct str *v = variable(s->vars, name); return v ? web_trim(*v) : (struct str){ "", 0 }; }
    if (web_is(name, "visibility")) return s->invisible ? WORD("hidden") : WORD("visible");
    if (web_is(name, "position")) return s->position == P_STATIC ? WORD("static") : s->position == P_RELATIVE ? WORD("relative") : s->position == P_ABSOLUTE ? WORD("absolute") : WORD("fixed");
    if (web_is(name, "float")) return s->side == 1 ? WORD("left") : s->side == 2 ? WORD("right") : WORD("none");
    if (has(name, "overflow")) return s->clip == 1 ? WORD("hidden") : s->clip == 2 ? WORD("auto") : WORD("visible");
    if (web_is(name, "box-sizing")) return s->border_box ? WORD("border-box") : WORD("content-box");
    if (web_is(name, "color")) return print_color(buf, size, s->color);
    if (web_is(name, "background-color")) return s->has_back ? print_color(buf, size, s->paint_color) : WORD("rgba(0, 0, 0, 0)");
    if (web_is(name, "font-size")) return print_px(buf, size, s->size);
    if (web_is(name, "font-weight")) return s->bold ? WORD("700") : WORD("400");
    if (web_is(name, "font-style")) return s->italic ? WORD("italic") : WORD("normal");
    if (web_is(name, "line-height")) return s->line <= 0 ? WORD("normal") : print_px(buf, size, s->line_px ? s->line : s->line * s->size);
    if (web_is(name, "text-align")) return s->align == AL_CENTER ? WORD("center") : s->align == AL_END ? WORD("right") : WORD("left");
    if (web_is(name, "white-space")) return s->white == WS_NORMAL ? WORD("normal") : s->white == WS_NOWRAP ? WORD("nowrap") : WORD("pre");
    if (web_is(name, "width") || web_is(name, "height")) {
        bool wide = web_is(name, "width");
        int around = 0;
        if (!s->border_box) for (int i = wide ? 1 : 0; i < 4; i += 2) around += s->border[i] + (int)s->padding[i].px;
        int v = e->box[wide ? 2 : 3] - around;
        return print_px(buf, size, v > 0 ? v : 0);
    }
    static const char *const sides[] = { "top", "right", "bottom", "left" };
    for (int i = 0; i < 4; i++) {
        if (!has(name, sides[i])) continue;
        if (begins(name, "margin")) return print_px(buf, size, s->margin[i].px);
        if (begins(name, "padding")) return print_px(buf, size, s->padding[i].px);
        if (begins(name, "border") && has(name, "width")) return print_px(buf, size, s->border[i]);
        if (web_is(name, sides[i])) return s->inset[i].kind == L_SET ? print_px(buf, size, s->inset[i].px) : WORD("auto");
    }
    return (struct str){ "", 0 };
}
