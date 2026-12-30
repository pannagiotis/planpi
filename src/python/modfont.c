/* The _font module: text in fonts of any size. /lib/fonts.py finds the files. */
#include <string.h>

#include "py/runtime.h"
#include "py/objstr.h"
#include "py/unicode.h"
#include "port.h"
#include "font.h"

/* Drawn characters are kept, since the same ones come again and again. */
enum { SLOTS = 512, MAX_KEPT = 1 << 20 };
struct drawn { struct glyph g; int number, size; uint8_t mask[]; };
struct face {
    mp_obj_base_t base;
    mp_obj_t data;                              /* what font points into */
    struct font font;
    size_t kept;
    struct drawn *drawn[SLOTS];
};

static mp_obj_t face_make_new(const mp_obj_type_t *type, size_t n, size_t kw, const mp_obj_t *args) {
    mp_arg_check_num(n, kw, 1, 1, false);
    if (!mp_obj_is_type(args[0], &mp_type_bytes)) mp_raise_TypeError(MP_ERROR_TEXT("bytes are needed"));
    struct face *f = mp_obj_malloc(struct face, type);
    size_t len;
    const uint8_t *data = (const uint8_t *)mp_obj_str_get_data(args[0], &len);
    f->data = args[0];
    f->kept = 0;
    memset(f->drawn, 0, sizeof f->drawn);
    if (!font_open(&f->font, data, len)) mp_raise_ValueError(MP_ERROR_TEXT("not a font"));
    return MP_OBJ_FROM_PTR(f);
}

static int size_of(mp_obj_t o) {
    int size = mp_obj_get_int(o);
    if (size < 10 || size > 5000) mp_raise_ValueError(MP_ERROR_TEXT("wrong size"));
    return size;
}

/* The pen's place after so many units, in pixels. */
static int pixels(const struct face *f, int64_t units, int size) { return (int)((units * size * 2 / (f->font.units * 10) + 1) >> 1); }

static struct drawn *draw(struct face *f, int number, int size) {
    struct drawn **slot = &f->drawn[(unsigned)(number * 31 + size * 7) % SLOTS], *d = *slot;
    if (d && d->number == number && d->size == size) return d;
    struct glyph g;
    if (!font_box(&f->font, number, size, &g)) g = (struct glyph){ 0 };
    size_t bytes = sizeof *d + g.w * g.h;
    if (f->kept + bytes > MAX_KEPT) { memset(f->drawn, 0, sizeof f->drawn); f->kept = 0; }
    d = m_malloc(bytes);
    d->g = g;
    d->number = number;
    d->size = size;
    if (g.w) {
        float *room = m_new(float, g.w * g.h + 2);
        font_draw(&f->font, number, size, &g, d->mask, room);
        m_del(float, room, g.w * g.h + 2);
    }
    f->kept += bytes;
    return *slot = d;
}

/* widths(text, size): where the pen is before each character, and after the last one */
static mp_obj_t face_widths(mp_obj_t self, mp_obj_t text, mp_obj_t size_in) {
    struct face *f = MP_OBJ_TO_PTR(self);
    size_t len;
    const byte *s = (const byte *)mp_obj_str_get_data(text, &len), *end = s + len;
    int size = size_of(size_in), n = utf8_charlen(s, len), i = 0;
    mp_obj_list_t *list = MP_OBJ_TO_PTR(mp_obj_new_list(n + 1, NULL));
    int64_t units = 0;
    for (; s < end && i < n; s = utf8_next_char(s)) {
        list->items[i++] = mp_obj_new_int(pixels(f, units, size));
        units += font_advance(&f->font, font_find(&f->font, utf8_get_char(s)));
    }
    while (i <= n) list->items[i++] = mp_obj_new_int(pixels(f, units, size));
    return MP_OBJ_FROM_PTR(list);
}
static MP_DEFINE_CONST_FUN_OBJ_3(widths_obj, face_widths);

/* height(size): (above the baseline, below it, between lines) */
static mp_obj_t face_height(mp_obj_t self, mp_obj_t size_in) {
    struct face *f = MP_OBJ_TO_PTR(self);
    int size = size_of(size_in);
    mp_obj_t t[3] = { mp_obj_new_int(pixels(f, f->font.ascent, size)), mp_obj_new_int(pixels(f, f->font.descent, size)), mp_obj_new_int(pixels(f, f->font.gap, size)) };
    return mp_obj_new_tuple(3, t);
}
static MP_DEFINE_CONST_FUN_OBJ_2(height_obj, face_height);

static void need_screen(void) { if (screen_owner != task_pid() || !draw_buffer) mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("this program does not own the screen")); }
static void draw_run(struct face *f, int x, int y, const byte *s, const byte *end, int size, uint32_t color) {
    if (x < -0x100000 || x > 0x100000 || y < -0x100000 || y > 0x100000) return;
    int64_t units = 0;
    for (; s < end; s = utf8_next_char(s)) {
        int number = font_find(&f->font, utf8_get_char(s)), at = x + pixels(f, units, size);
        if (at > gfx_w + 1000) break;
        if (at > -1000 - size) {
            const struct drawn *d = draw(f, number, size);
            if (d->g.w) draw_mask(at + d->g.x, y + d->g.y, d->g.w, d->g.h, d->mask, color);
        }
        units += font_advance(&f->font, number);
    }
}

/* draw(x, y, text, size, color): on the screen, for the program that owns it; y: the baseline */
static mp_obj_t face_draw(size_t n, const mp_obj_t *args) {
    (void)n;
    struct face *f = MP_OBJ_TO_PTR(args[0]);
    int x = mp_obj_get_int(args[1]), y = mp_obj_get_int(args[2]), size = size_of(args[4]), color = mp_obj_get_int(args[5]);
    size_t len;
    const byte *s = (const byte *)mp_obj_str_get_data(args[3], &len);
    need_screen();
    draw_run(f, x, y, s, s + len, size, color);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(draw_obj, 6, 6, face_draw);

static const mp_rom_map_elem_t face_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_widths), MP_ROM_PTR(&widths_obj) },
    { MP_ROM_QSTR(MP_QSTR_height), MP_ROM_PTR(&height_obj) },
    { MP_ROM_QSTR(MP_QSTR_draw), MP_ROM_PTR(&draw_obj) },
};
static MP_DEFINE_CONST_DICT(face_locals, face_locals_table);
static MP_DEFINE_CONST_OBJ_TYPE(type_face, MP_QSTR_Font, MP_TYPE_FLAG_NONE, make_new, face_make_new, locals_dict, &face_locals);

/* ---- Drawing(text, color, font): the text of a "drawing", read once. WINDOWS.md describes it.
 * color(name) gives the number of a color, font(name) a Font. ---- */
struct thing { char kind; uint8_t font; uint16_t size; int x, y, w, h; uint32_t color; uint32_t from, len; bool fresh; };
    /* size: of letters, or how round an area is; w of a text: how many bytes of text come before it; fresh: it begins a paragraph */
enum { GROUP = 64, FONTS = 16 };
struct group { int top, bottom; };              /* where the things of one group are: most needn't be looked at */
struct drawing { mp_obj_base_t base; mp_obj_t text, font; int count; struct thing *things; struct group *groups; mp_obj_t names[FONTS], faces[FONTS]; int fonts, long_, mark_a, mark_b; };

static bool next_word(const char **p, const char *end, const char **word, int *len) {
    const char *q = *p;
    *word = q;
    while (q < end && *q != ' ') q++;
    *len = q - *word;
    *p = q < end ? q + 1 : q;
    return *len > 0;
}
static int number_of(const char *p, int len) {
    bool minus = len && *p == '-';
    int v = 0;
    for (int i = minus; i < len; i++) { if (p[i] < '0' || p[i] > '9') return 0; if (v < 1 << 26) v = v * 10 + p[i] - '0'; }
    return minus ? -v : v;
}
static bool hex_color(const char *p, int len, uint32_t *out) {
    uint32_t v = 0;                             /* the highest byte: how much shows through */
    if ((len != 7 && len != 9) || *p != '#') return false;
    for (int i = 1; i < len; i++) { int c = p[i] | 32, d = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1; if (d < 0) return false; v = v << 4 | d; }
    *out = len == 7 ? v : v >> 8 | (255 - (v & 255)) << 24;
    return true;
}

static mp_obj_t drawing_make_new(const mp_obj_type_t *type, size_t n, size_t kw, const mp_obj_t *args) {
    mp_arg_check_num(n, kw, 3, 3, false);
    struct drawing *d = m_malloc0(sizeof *d);
    d->base.type = type;
    d->text = args[0];
    d->font = args[2];
    size_t len;
    const char *text = mp_obj_str_get_data(args[0], &len), *end = text + len;
    int room = 0;
    bool fresh = false;
    for (const char *p = text; p < end;) {
        const char *stop = memchr(p, '\n', end - p), *line = p, *w[6];
        int l[6], words = 1;
        if (!stop) stop = end;
        p = stop + 1;
        if (!next_word(&line, stop, &w[0], &l[0])) continue;
        if (l[0] == 3 && !memcmp(w[0], "new", 3)) { fresh = true; continue; }
        char kind = l[0] == 4 && !memcmp(w[0], "fill", 4) ? 'f' : l[0] == 4 && !memcmp(w[0], "text", 4) ? 't' : l[0] == 7 && !memcmp(w[0], "picture", 7) ? 'p' : l[0] == 4 && !memcmp(w[0], "hand", 4) ? 'h' : 0;
        int need = kind == 'p' || kind == 'h' ? 5 : 6;         /* the last of a text or picture is the rest of the line */
        while (kind && words < need && next_word(&line, stop, &w[words], &l[words])) words++;
        if (!kind || words < need || (kind != 'f' && kind != 'h' && line >= stop)) continue;
        struct thing t = { .kind = kind, .x = number_of(w[1], l[1]), .y = number_of(w[2], l[2]) };
        if (kind == 't') {
            int size = number_of(w[3], l[3]), i = 0;
            t.size = size < 10 ? 10 : size > 5000 ? 5000 : size;
            for (; i < d->fonts; i++) { size_t m; const char *name = mp_obj_str_get_data(d->names[i], &m); if ((int)m == l[4] && !memcmp(name, w[4], m)) break; }
            if (i == FONTS) i = 0;
            else if (i == d->fonts) d->names[d->fonts++] = mp_obj_new_str(w[4], l[4]);
            t.font = i;
            t.fresh = fresh;
            fresh = false;
            t.w = d->long_;
            d->long_ += stop - line;
        } else {
            t.w = number_of(w[3], l[3]);
            t.h = number_of(w[4], l[4]);
            if (kind == 'f' && line < stop) { int r = number_of(line, stop - line); t.size = r < 0 ? 0 : r > 250 ? 250 : r; }
        }
        if (kind != 'p' && kind != 'h' && !hex_color(w[5], l[5], &t.color)) t.color = mp_obj_get_int_truncated(mp_call_function_1(args[1], mp_obj_new_str(w[5], l[5]))) & 0xFFFFFF;
        t.from = line - text;
        t.len = stop - line;
        if (d->count == room) { d->things = m_renew(struct thing, d->things, room, room ? room * 2 : 64); room = room ? room * 2 : 64; }
        d->things[d->count++] = t;
    }
    d->groups = m_new(struct group, d->count / GROUP + 1);
    for (int i = 0; i < d->count; i++) {
        const struct thing *t = &d->things[i];
        struct group *g = &d->groups[i / GROUP];
        int top = t->kind == 't' ? t->y - t->size / 7 - 2 : t->y, bottom = t->kind == 't' ? t->y + t->size / 20 + 2 : t->y + t->h;
        if (i % GROUP == 0) *g = (struct group){ top, bottom };
        g->top = MIN(g->top, top);
        g->bottom = MAX(g->bottom, bottom);
    }
    return MP_OBJ_FROM_PTR(d);
}

static float square_root(float v) { asm("sqrtss %1, %0" : "=x"(v) : "x"(v)); return v; }
static void plain_area(int x, int y, int w, int h, uint32_t color) {
    if (!(color >> 24)) { draw_fill(x, y, w, h, color); return; }
    if (w < 1 || h < 1 || w > 1 << 16) return;
    if (y < 0) { h += y; y = 0; }
    uint8_t *mask = m_new(uint8_t, w);
    memset(mask, 255 - (color >> 24), w);
    for (int i = 0; i < h && y + i < gfx_h; i++) draw_mask(x, y + i, w, 1, mask, color & 0xFFFFFF);
    m_del(uint8_t, mask, w);
}
static void round_area(int x, int y, int w, int h, int r, uint32_t color) {
    r = MIN(r, MIN(w, h) / 2);
    if (r < 1) { plain_area(x, y, w, h, color); return; }
    plain_area(x + r, y, w - 2 * r, r, color);
    plain_area(x, y + r, w, h - 2 * r, color);
    plain_area(x + r, y + h - r, w - 2 * r, r, color);
    int full = 255 - (color >> 24);
    uint8_t *mask = m_new(uint8_t, r * r);
    for (int k = 0; k < 4; k++) {
        bool right = k & 1, low = k & 2;
        for (int i = 0; i < r * r; i++) {
            float dx = right ? i % r + 0.5f : r - i % r - 0.5f, dy = low ? i / r + 0.5f : r - i / r - 0.5f, in = r + 0.5f - square_root(dx * dx + dy * dy);
            mask[i] = in <= 0 ? 0 : in >= 1 ? full : (int)(in * full);
        }
        draw_mask(right ? x + w - r : x, low ? y + h - r : y, r, r, mask, color & 0xFFFFFF);
    }
    m_del(uint8_t, mask, r * r);
}

/* ---- marking text with the mouse. A place is a number of bytes of text, counted over all texts. ---- */
static struct face *face_of(struct drawing *d, const struct thing *t) {
    if (!d->faces[t->font]) d->faces[t->font] = mp_call_function_1(d->font, d->names[t->font]);
    return mp_obj_is_type(d->faces[t->font], &type_face) ? MP_OBJ_TO_PTR(d->faces[t->font]) : NULL;
}
static const byte *bytes_of(struct drawing *d, const struct thing *t) {
    size_t len;
    return (const byte *)mp_obj_str_get_data(d->text, &len) + t->from;
}
/* How far the pen is after the first so many bytes of a text. */
static int pen_at(struct drawing *d, const struct thing *t, int bytes) {
    struct face *f = face_of(d, t);
    const byte *s = bytes_of(d, t), *end = s + bytes;
    int64_t units = 0;
    for (; f && s < end; s = utf8_next_char(s)) units += font_advance(&f->font, font_find(&f->font, utf8_get_char(s)));
    return f ? pixels(f, units, t->size) : 0;
}
static int above(const struct thing *t) { return t->y - t->size * 95 / 1000; }
static int below(const struct thing *t) { return t->y + t->size * 25 / 1000 + 1; }

/* at(x, y): the place nearest to there, or -1 */
static mp_obj_t drawing_at(mp_obj_t self, mp_obj_t x_in, mp_obj_t y_in) {
    struct drawing *d = MP_OBJ_TO_PTR(self);
    int x = mp_obj_get_int(x_in), y = mp_obj_get_int(y_in), best = -1;
    int64_t least = INT64_MAX;
    for (int i = 0; i < d->count; i++) {
        const struct thing *t = &d->things[i];
        if (t->kind != 't') continue;
        int64_t far = (y < above(t) ? above(t) - (int64_t)y : y >= below(t) ? (int64_t)y - below(t) + 1 : 0) * 4;
        if (far >= least) continue;
        int wide = x <= t->x ? 0 : pen_at(d, t, t->len);
        far += x < t->x ? t->x - (int64_t)x : x > (int64_t)t->x + wide ? x - (int64_t)t->x - wide : 0;
        if (far >= least) continue;
        least = far;
        best = i;
    }
    if (best < 0) return MP_OBJ_NEW_SMALL_INT(-1);
    const struct thing *t = &d->things[best];
    struct face *f = face_of(d, t);
    const byte *start = bytes_of(d, t), *s = start, *end = s + t->len;
    int64_t units = 0;
    while (f && s < end) {
        int more = font_advance(&f->font, font_find(&f->font, utf8_get_char(s)));
        if ((int64_t)t->x + pixels(f, units + more / 2, t->size) > x) break;
        units += more;
        s = utf8_next_char(s);
    }
    return MP_OBJ_NEW_SMALL_INT(t->w + (s < end ? s - start : (int)t->len));
}
static MP_DEFINE_CONST_FUN_OBJ_3(drawing_at_obj, drawing_at);

/* word(place): (start, end) of the word there */
static mp_obj_t drawing_word(mp_obj_t self, mp_obj_t place) {
    struct drawing *d = MP_OBJ_TO_PTR(self);
    int at = mp_obj_get_int(place), a = at, b = at;
    for (int i = 0; i < d->count; i++) {
        const struct thing *t = &d->things[i];
        if (t->kind != 't' || at < t->w || at > t->w + (int)t->len || !t->len) continue;
        const byte *s = bytes_of(d, t);
        for (a = b = at - t->w; a > 0 && s[a - 1] != ' '; a--) { }
        while (b < (int)t->len && s[b] != ' ') b++;
        a += t->w;
        b += t->w;
        if (b > at) break;                      /* or it is the next text that begins here */
    }
    mp_obj_t o[2] = { MP_OBJ_NEW_SMALL_INT(a), MP_OBJ_NEW_SMALL_INT(b) };
    return mp_obj_new_tuple(2, o);
}
static MP_DEFINE_CONST_FUN_OBJ_2(drawing_word_obj, drawing_word);

/* text_at(x, y): (the text that is seen there, number of the character in it), or None */
static mp_obj_t drawing_text_at(mp_obj_t self, mp_obj_t x_in, mp_obj_t y_in) {
    struct drawing *d = MP_OBJ_TO_PTR(self);
    int x = mp_obj_get_int(x_in), y = mp_obj_get_int(y_in);
    for (int i = d->count - 1; i >= 0; i--) {
        const struct thing *t = &d->things[i];
        if (t->kind != 't' || y < above(t) || y >= below(t) || x < t->x || x >= (int64_t)t->x + pen_at(d, t, t->len)) continue;
        const byte *start = bytes_of(d, t), *s = start, *end = s + t->len;
        struct face *f = face_of(d, t);
        int64_t units = 0;
        int n = 0;
        for (; f && s < end; s = utf8_next_char(s), n++) {
            units += font_advance(&f->font, font_find(&f->font, utf8_get_char(s)));
            if ((int64_t)t->x + pixels(f, units, t->size) > x) break;
        }
        mp_obj_t o[2] = { mp_obj_new_str((const char *)start, t->len), MP_OBJ_NEW_SMALL_INT(n) };
        return mp_obj_new_tuple(2, o);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(drawing_text_at_obj, drawing_text_at);

/* The part of a text that is between two places. */
static bool part_of(const struct thing *t, int a, int b, int *from, int *to) {
    *from = MAX(a - t->w, 0);
    *to = MIN(b - t->w, (int)t->len);
    return t->kind == 't' && *from < *to;
}

/* copy(a, b): the text between two places; lines of a paragraph become one */
static mp_obj_t drawing_copy(mp_obj_t self, mp_obj_t a_in, mp_obj_t b_in) {
    struct drawing *d = MP_OBJ_TO_PTR(self);
    int a = mp_obj_get_int(a_in), b = mp_obj_get_int(b_in), from, to;
    const struct thing *last = NULL;
    vstr_t v;
    vstr_init(&v, 256);
    bool fresh = false;
    for (int i = 0; i < d->count; i++) {
        const struct thing *t = &d->things[i];
        if (t->kind == 't') fresh |= t->fresh;
        if (!part_of(t, a, b, &from, &to)) continue;
        const byte *s = bytes_of(d, t);
        while (from > 0 && UTF8_IS_CONT(s[from])) from--;
        while (to < (int)t->len && UTF8_IS_CONT(s[to])) to++;
        if (last) {
            int gap = t->x - last->x - pen_at(d, last, last->len), apart = t->y > last->y ? t->y - last->y : last->y - t->y;
            bool line = gap >= -2 && apart * 15 < MAX(t->size, last->size), space = v.len && (v.buf[v.len - 1] == ' ' || s[from] == ' ');
            if (line) { if (gap * 10 > t->size && fresh) vstr_add_byte(&v, '\t'); else if (!space && gap * 80 > t->size) vstr_add_byte(&v, ' '); }
            else if (fresh) vstr_add_byte(&v, '\n');
            else if (!space) vstr_add_byte(&v, ' ');
        }
        vstr_add_strn(&v, (const char *)s + from, to - from);
        last = t;
        fresh = false;
    }
    return mp_obj_new_str_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_3(drawing_copy_obj, drawing_copy);

/* mark(a, b): what is between is drawn as marked */
static mp_obj_t drawing_mark(mp_obj_t self, mp_obj_t a, mp_obj_t b) {
    struct drawing *d = MP_OBJ_TO_PTR(self);
    d->mark_a = mp_obj_get_int(a);
    d->mark_b = mp_obj_get_int(b);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(drawing_mark_obj, drawing_mark);

/* band(a, b): (top, bottom) of the texts between two places */
static mp_obj_t drawing_band(mp_obj_t self, mp_obj_t a_in, mp_obj_t b_in) {
    struct drawing *d = MP_OBJ_TO_PTR(self);
    int a = mp_obj_get_int(a_in), b = mp_obj_get_int(b_in), top = 0, bottom = 0, from, to;
    for (int i = 0; i < d->count; i++) {
        const struct thing *t = &d->things[i];
        if (!part_of(t, a, b, &from, &to)) continue;
        top = top < bottom ? MIN(top, above(t)) : above(t);
        bottom = MAX(bottom, below(t));
    }
    mp_obj_t o[2] = { MP_OBJ_NEW_SMALL_INT(top), MP_OBJ_NEW_SMALL_INT(bottom) };
    return mp_obj_new_tuple(2, o);
}
static MP_DEFINE_CONST_FUN_OBJ_3(drawing_band_obj, drawing_band);

/* hand(x, y): None, or the address of the link there; "" if there is something else to click on */
static mp_obj_t drawing_hand(mp_obj_t self, mp_obj_t x_in, mp_obj_t y_in) {
    struct drawing *d = MP_OBJ_TO_PTR(self);
    int x = mp_obj_get_int(x_in), y = mp_obj_get_int(y_in);
    for (int g = d->count ? (d->count - 1) / GROUP : -1; g >= 0; g--) {
        if (y < d->groups[g].top || y >= d->groups[g].bottom) continue;
        for (int i = MIN(d->count, (g + 1) * GROUP) - 1; i >= g * GROUP; i--) {
            const struct thing *t = &d->things[i];
            if (t->kind == 'h' && x >= t->x && x - t->x < t->w && y >= t->y && y - t->y < t->h) return mp_obj_new_str((const char *)bytes_of(d, t), t->len);
        }
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(drawing_hand_obj, drawing_hand);

/* draw(x, y, top, bottom, picture): what is between top and bottom, with its corner at x, y on the screen. picture(name, x, y) draws those. */
static mp_obj_t drawing_draw(size_t n, const mp_obj_t *args) {
    (void)n;
    struct drawing *d = MP_OBJ_TO_PTR(args[0]);
    int x = mp_obj_get_int(args[1]), y = mp_obj_get_int(args[2]), top = mp_obj_get_int(args[3]), bottom = mp_obj_get_int(args[4]);
    size_t len;
    const char *text = mp_obj_str_get_data(d->text, &len);
    need_screen();
    for (int i = 0; i < d->count; i++) {
        const struct thing *t = &d->things[i];
        if (i % GROUP == 0 && (d->groups[i / GROUP].top >= bottom || d->groups[i / GROUP].bottom <= top)) { i += GROUP - 1; continue; }
        if (t->kind == 't') {
            if (t->y + t->size / 20 + 2 <= top || t->y - t->size / 7 - 2 >= bottom) continue;
            struct face *f = face_of(d, t);
            if (f) draw_run(f, x + t->x, y + t->y, (const byte *)text + t->from, (const byte *)text + t->from + t->len, t->size, t->color);
            int from, to;
            if (f && part_of(t, d->mark_a, d->mark_b, &from, &to)) {
                int left = pen_at(d, t, from);
                plain_area(x + t->x + left, y + above(t), pen_at(d, t, to) - left, below(t) - above(t), 0x902F6FD0);     /* can be seen on any color */
            }
        } else if (t->kind != 'h' && t->y < bottom && t->y + t->h > top && t->w > 0 && t->h > 0) {
            if (t->kind == 'f') round_area(x + t->x, y + t->y, t->w, t->h, t->size, t->color);
            else {
                mp_obj_t a[3] = { mp_obj_new_str(text + t->from, t->len), MP_OBJ_NEW_SMALL_INT(x + t->x), MP_OBJ_NEW_SMALL_INT(y + t->y) };
                mp_call_function_n_kw(args[5], 3, 0, a);
            }
        }
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(drawing_draw_obj, 6, 6, drawing_draw);

/* pictures(): [(name, x, y, width, height)] */
static mp_obj_t drawing_pictures(mp_obj_t self) {
    struct drawing *d = MP_OBJ_TO_PTR(self);
    size_t len;
    const char *text = mp_obj_str_get_data(d->text, &len);
    mp_obj_t out = mp_obj_new_list(0, NULL);
    for (int i = 0; i < d->count; i++) {
        const struct thing *t = &d->things[i];
        if (t->kind != 'p') continue;
        mp_obj_t o[5] = { mp_obj_new_str(text + t->from, t->len), MP_OBJ_NEW_SMALL_INT(t->x), MP_OBJ_NEW_SMALL_INT(t->y), MP_OBJ_NEW_SMALL_INT(t->w), MP_OBJ_NEW_SMALL_INT(t->h) };
        mp_obj_list_append(out, mp_obj_new_tuple(5, o));
    }
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_1(drawing_pictures_obj, drawing_pictures);

static const mp_rom_map_elem_t drawing_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_draw), MP_ROM_PTR(&drawing_draw_obj) },
    { MP_ROM_QSTR(MP_QSTR_pictures), MP_ROM_PTR(&drawing_pictures_obj) },
    { MP_ROM_QSTR(MP_QSTR_at), MP_ROM_PTR(&drawing_at_obj) },
    { MP_ROM_QSTR(MP_QSTR_text_at), MP_ROM_PTR(&drawing_text_at_obj) },
    { MP_ROM_QSTR(MP_QSTR_word), MP_ROM_PTR(&drawing_word_obj) },
    { MP_ROM_QSTR(MP_QSTR_copy), MP_ROM_PTR(&drawing_copy_obj) },
    { MP_ROM_QSTR(MP_QSTR_mark), MP_ROM_PTR(&drawing_mark_obj) },
    { MP_ROM_QSTR(MP_QSTR_band), MP_ROM_PTR(&drawing_band_obj) },
    { MP_ROM_QSTR(MP_QSTR_hand), MP_ROM_PTR(&drawing_hand_obj) },
};
static MP_DEFINE_CONST_DICT(drawing_locals, drawing_locals_table);
static MP_DEFINE_CONST_OBJ_TYPE(type_drawing, MP_QSTR_Drawing, MP_TYPE_FLAG_NONE, make_new, drawing_make_new, locals_dict, &drawing_locals);

static const mp_rom_map_elem_t font_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__font) },
    { MP_ROM_QSTR(MP_QSTR_Font), MP_ROM_PTR(&type_face) },
    { MP_ROM_QSTR(MP_QSTR_Drawing), MP_ROM_PTR(&type_drawing) },
};
static MP_DEFINE_CONST_DICT(font_globals, font_globals_table);
const mp_obj_module_t font_module = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&font_globals };
MP_REGISTER_MODULE(MP_QSTR__font, font_module);
