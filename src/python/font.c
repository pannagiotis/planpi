/* Draws characters from their outlines, smoothed: each pixel gets as much color as the
 * outline covers of it. For every line of the outline, the area to its right is added up;
 * the sums from left to right are then what is inside. */
#include "font.h"
#include <string.h>

enum { HEAD = 18, ENTRY = 8, MAX_SIDE = 1000 };

static int u16(const struct font *f, size_t at) { return at + 2 <= f->size ? f->data[at] | f->data[at + 1] << 8 : 0; }
static int s16(const struct font *f, size_t at) { return (int16_t)u16(f, at); }

bool font_open(struct font *f, const uint8_t *data, size_t size) {
    *f = (struct font){ .data = data, .size = size };
    if (size < HEAD || size > 1 << 28 || memcmp(data, "kolfont1", 8)) return false;
    f->units = u16(f, 8);
    f->ascent = u16(f, 10);
    f->descent = u16(f, 12);
    f->gap = u16(f, 14);
    f->count = u16(f, 16);
    return f->units >= 16 && f->count && HEAD + (size_t)f->count * ENTRY <= size;
}

static int find(const struct font *f, uint32_t c) {
    int lo = 0, hi = f->count;
    while (lo < hi) {
        int mid = (lo + hi) / 2, code = u16(f, HEAD + mid * ENTRY);
        if (code == (int)c) return mid;
        if (code < (int)c) lo = mid + 1; else hi = mid;
    }
    return -1;
}

int font_find(const struct font *f, uint32_t c) {
    int n = c < 0x10000 ? find(f, c) : -1;
    if (n < 0) n = find(f, 0xFFFD);
    if (n < 0) n = find(f, '?');
    return n < 0 ? 0 : n;
}

int font_advance(const struct font *f, int number) { return u16(f, HEAD + number * ENTRY + 2); }

static size_t outline(const struct font *f, int number) {
    size_t at = HEAD + number * ENTRY + 4;
    return u16(f, at) | (size_t)u16(f, at + 2) << 16;
}

static int down(float v) { int i = (int)v; return i > v ? i - 1 : i; }

bool font_box(const struct font *f, int number, int size, struct glyph *g) {
    size_t at = outline(f, number);
    int contours = u16(f, at), x0 = 1 << 20, y0 = 1 << 20, x1 = -(1 << 20), y1 = -(1 << 20);
    at += 2;
    while (contours-- > 0 && at < f->size) {
        int points = u16(f, at);
        at += 2;
        for (; points > 0 && at < f->size; points--, at += 4) {
            int x = s16(f, at) >> 1, y = -s16(f, at + 2);
            if (x < x0) x0 = x;
            if (x > x1) x1 = x;
            if (y < y0) y0 = y;
            if (y > y1) y1 = y;
        }
    }
    if (x0 >= x1 || y0 >= y1 || size < 10 || size > 5000) return false;
    float scale = size / 10.0f / f->units;
    g->x = down(x0 * scale);
    g->y = down(y0 * scale);
    g->w = down(x1 * scale) + 2 - g->x;
    g->h = down(y1 * scale) + 2 - g->y;
    return g->w <= MAX_SIDE && g->h <= MAX_SIDE;
}

struct canvas { float *sums; int w, h; };
struct point { float x, y; };

static void line(struct canvas *c, struct point a, struct point b) {
    if (a.y == b.y) return;
    float sign = 1;
    if (a.y > b.y) { struct point t = a; a = b; b = t; sign = -1; }
    float slope = (b.x - a.x) / (b.y - a.y), x = a.x;
    if (a.y < 0) { x -= a.y * slope; a.y = 0; }
    for (int y = (int)a.y; y < c->h && y < b.y; y++) {
        float *row = c->sums + y * c->w;
        float top = y > a.y ? y : a.y, bottom = y + 1 < b.y ? y + 1 : b.y, high = bottom - top;
        float next = x + slope * high, d = sign * high;
        float x0 = x < next ? x : next, x1 = x < next ? next : x;
        x = next;
        if (x0 < 0) x0 = 0;
        if (x1 < x0) x1 = x0;
        if (x1 > c->w - 1) x1 = c->w - 1;
        if (x0 > x1) x0 = x1;
        int first = (int)x0, last = down(x1);
        if (last < x1) last++;                  /* rounded up */
        if (last <= first + 1) {                /* within one pixel */
            float middle = (x0 + x1) / 2 - first;
            row[first] += d * (1 - middle);
            row[first + 1] += d * middle;
            continue;
        }
        float s = 1 / (x1 - x0), left = 1 - (x0 - first), right = x1 - last + 1;
        float a0 = s * left * left / 2, am = s * right * right / 2;
        row[first] += d * a0;
        if (last == first + 2) row[first + 1] += d * (1 - a0 - am);
        else {
            float a1 = s * (1.5f - (x0 - first));
            row[first + 1] += d * (a1 - a0);
            for (int i = first + 2; i < last - 1; i++) row[i] += d * s;
            float a2 = a1 + (last - first - 3) * s;
            row[last - 1] += d * (1 - a2 - am);
        }
        row[last] += d * am;
    }
}

static void curve(struct canvas *c, struct point a, struct point b, struct point d) {
    float ex = a.x - 2 * b.x + d.x, ey = a.y - 2 * b.y + d.y, bend = ex * ex + ey * ey;
    int n = bend < 0.3f ? 1 : bend < 4 ? 2 : bend < 60 ? 4 : bend < 1000 ? 8 : 16;
    struct point from = a;
    for (int i = 1; i <= n; i++) {
        float t = (float)i / n, u = 1 - t;
        struct point to = { u * u * a.x + 2 * u * t * b.x + t * t * d.x, u * u * a.y + 2 * u * t * b.y + t * t * d.y };
        line(c, from, to);
        from = to;
    }
}

void font_draw(const struct font *f, int number, int size, const struct glyph *g, uint8_t *mask, float *room) {
    struct canvas c = { room, g->w, g->h };
    float scale = size / 10.0f / f->units;
    memset(room, 0, (g->w * g->h + 2) * sizeof *room);
    size_t at = outline(f, number);
    int contours = u16(f, at);
    at += 2;
    while (contours-- > 0 && at < f->size) {
        int n = u16(f, at);
        size_t points = at + 2;
        at = points + n * 4;
        if (n < 2 || at > f->size) continue;
#define POINT(i) (struct point){ (s16(f, points + (i) * 4) >> 1) * scale - g->x, -s16(f, points + (i) * 4 + 2) * scale - g->y }
#define ON(i) (f->data[points + (i) * 4] & 1)
        struct point first = POINT(0), last = POINT(n - 1), here, control = first;
        bool curved = !ON(0);                   /* control is waiting for the end of its curve */
        if (curved) first = ON(n - 1) ? last : (struct point){ (first.x + last.x) / 2, (first.y + last.y) / 2 };
        here = first;
        for (int i = 1; i < n; i++) {
            struct point p = POINT(i);
            if (ON(i)) {
                if (curved) curve(&c, here, control, p); else line(&c, here, p);
                here = p;
                curved = false;
            } else {
                if (curved) {
                    struct point middle = { (control.x + p.x) / 2, (control.y + p.y) / 2 };
                    curve(&c, here, control, middle);
                    here = middle;
                }
                control = p;
                curved = true;
            }
        }
        if (curved) curve(&c, here, control, first); else line(&c, here, first);
    }
    float sum = 0;
    for (int i = 0; i < g->w * g->h; i++) {
        sum += room[i];
        float v = sum < 0 ? -sum : sum;
        mask[i] = v >= 1 ? 255 : (int)(v * 255 + 0.5f);
    }
}
