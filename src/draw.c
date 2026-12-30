/* Drawing into the buffer that screen.c shows. Everything is cut off at the clip
 * rectangle, so no position or size can write outside the buffer. */
#include "kernel.h"

uint32_t *draw_buffer;                          /* gfx_w * gfx_h pixels, or NULL */
int gfx_w = 1024, gfx_h = 768;
static int clip_x0, clip_y0, clip_x1, clip_y1;

struct area { int x0, y0, x1, y1; };

static int limit(int64_t v, int lo, int hi) { return v < lo ? lo : v > hi ? hi : (int)v; }

static bool visible(int x, int y, int w, int h, struct area *a) {
    if (!draw_buffer || w <= 0 || h <= 0) return false;
    a->x0 = limit(x, clip_x0, clip_x1);
    a->y0 = limit(y, clip_y0, clip_y1);
    a->x1 = limit((int64_t)x + w, clip_x0, clip_x1);
    a->y1 = limit((int64_t)y + h, clip_y0, clip_y1);
    return a->x0 < a->x1 && a->y0 < a->y1;
}

bool draw_visible(int x, int y, int w, int h) { struct area a; return visible(x, y, w, h, &a); }

void draw_clip(int x, int y, int w, int h) {
    clip_x0 = limit(x, 0, gfx_w);
    clip_y0 = limit(y, 0, gfx_h);
    clip_x1 = limit((int64_t)x + (w > 0 ? w : 0), clip_x0, gfx_w);
    clip_y1 = limit((int64_t)y + (h > 0 ? h : 0), clip_y0, gfx_h);
}

void draw_clipped(int out[4]) {
    out[0] = clip_x0; out[1] = clip_y0; out[2] = clip_x1 - clip_x0; out[3] = clip_y1 - clip_y0;
}

void draw_fill(int x, int y, int w, int h, uint32_t color) {
    struct area a;
    if (!visible(x, y, w, h, &a)) return;
    for (int j = a.y0; j < a.y1; j++) {
        uint32_t *p = draw_buffer + j * gfx_w;
        for (int i = a.x0; i < a.x1; i++) p[i] = color;
    }
}

/* Halves the brightness, for shadows. */
void draw_shade(int x, int y, int w, int h) {
    struct area a;
    if (!visible(x, y, w, h, &a)) return;
    for (int j = a.y0; j < a.y1; j++) {
        uint32_t *p = draw_buffer + j * gfx_w;
        for (int i = a.x0; i < a.x1; i++) p[i] = p[i] >> 1 & 0x7F7F7F;
    }
}

/* From one color at the top to another at the bottom. */
void draw_gradient(int x, int y, int w, int h, uint32_t from, uint32_t to) {
    struct area a;
    if (!visible(x, y, w, h, &a) || h > 0x10000) return;
    for (int j = a.y0; j < a.y1; j++) {
        uint32_t color = 0, *p = draw_buffer + j * gfx_w;
        for (int s = 0; s < 24; s += 8) {
            int f = from >> s & 255, t = to >> s & 255;
            color |= (uint32_t)(f + (t - f) * (j - y) / h) << s;
        }
        for (int i = a.x0; i < a.x1; i++) p[i] = color;
    }
}

/* Finds a character in the font, which is sorted; a box for those it lacks. */
struct __attribute__((packed)) font_entry { uint16_t code; uint8_t rows[16]; };
extern const struct font_entry font_data[], font_data_end[];

const uint8_t *font_glyph(uint32_t code) {
    if (code >= ' ' && code < 127) return font_data[code - ' '].rows;
    const struct font_entry *lo = font_data, *hi = font_data_end;
    while (lo < hi) {
        const struct font_entry *mid = lo + (hi - lo) / 2;
        if (mid->code == code) return mid->rows;
        if (mid->code < code) lo = mid + 1; else hi = mid;
    }
    return code == 0xFFFD ? font_data[0].rows : font_glyph(0xFFFD);
}

static void glyph(int x, int y, uint32_t c, uint32_t color, int style) {
    struct area a;
    int large = style & TEXT_LARGE ? 1 : 0;
    if (!visible(x, y, 8 << large, 16 << large, &a)) return;
    const uint8_t *rows = font_glyph(c);
    for (int j = a.y0; j < a.y1; j++) {
        uint8_t bits = rows[(j - y) >> large];
        if (style & TEXT_BOLD) bits |= bits >> 1;
        uint32_t *p = draw_buffer + j * gfx_w;
        for (int i = a.x0; i < a.x1; i++) if (bits & 0x80 >> ((i - x) >> large)) p[i] = color;
    }
}

/* One line of UTF-8; each character is 8 pixels wide and 16 high. */
void draw_text(int x, int y, const char *s, size_t len, uint32_t color, int style) {
    for (const char *end = s + len; s < end && x < gfx_w; x += style & TEXT_LARGE ? 16 : 8) glyph(x, y, utf8_next(&s, end), color, style);
}

/* A color through a mask: one byte for each pixel says how much of it. */
void draw_mask(int x, int y, int w, int h, const uint8_t *mask, uint32_t color) {
    struct area a;
    if (!visible(x, y, w, h, &a)) return;
    uint32_t rb = color & 0xFF00FF, g = color & 0xFF00;
    for (int j = a.y0; j < a.y1; j++) {
        const uint8_t *from = mask + (size_t)(j - y) * w + (a.x0 - x);
        uint32_t *p = draw_buffer + j * gfx_w;
        for (int i = a.x0; i < a.x1; i++, from++) {
            uint32_t m = *from + (*from >> 7), old = p[i];
            if (!m) continue;
            p[i] = ((rb * m + (old & 0xFF00FF) * (256 - m)) >> 8 & 0xFF00FF) | ((g * m + (old & 0xFF00) * (256 - m)) >> 8 & 0xFF00);
        }
    }
}

/* data holds w * h pixels of three bytes: red, green, blue. */
void draw_image(int x, int y, int w, int h, const uint8_t *data) {
    struct area a;
    if (!visible(x, y, w, h, &a)) return;
    for (int j = a.y0; j < a.y1; j++) {
        const uint8_t *from = data + ((size_t)(j - y) * w + (a.x0 - x)) * 3;
        uint32_t *p = draw_buffer + j * gfx_w;
        for (int i = a.x0; i < a.x1; i++, from += 3) p[i] = from[0] << 16 | from[1] << 8 | from[2];
    }
}

/* A row of the text console, with an underline as the cursor; the cells between two are marked. */
void draw_cells(int x, int y, const uint32_t *cells, int count, int cursor, int from, int to) {
    static const uint32_t colors[16] = {
        0x101418, 0x2050c0, 0x20a040, 0x20a0a0, 0xc03030, 0xa040a0, 0xb07020, 0xc8ccd0,
        0x707880, 0x60a0ff, 0x60e080, 0x60e0e0, 0xff7070, 0xff80d0, 0xf0e060, 0xffffff };
    struct area a;
    if (!visible(x, y, count * 8, 16, &a)) return;
    for (int c = (a.x0 - x) / 8; c <= (a.x1 - 1 - x) / 8; c++) {
        uint32_t code = cells[c] & 0x1FFFFF;
        bool marked = c >= from && c < to;
        draw_fill(x + c * 8, y, 8, 16, marked ? 0x35588C : colors[cells[c] >> 28]);
        if (code != ' ') glyph(x + c * 8, y, code, marked ? 0xffffff : colors[cells[c] >> 24 & 15], 0);
        if (c == cursor) draw_fill(x + c * 8, y + 13, 8, 3, colors[7]);
    }
}
