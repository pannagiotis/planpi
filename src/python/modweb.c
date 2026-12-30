/* The _web module: pages from the web. All the work is in webhtml.c, webcss.c and weblayout.c;
 * here is their memory, and what a program can ask about a page.
 *
 *     page = _web.Page(html, fonts, check, scripts, inner)     # bytes in UTF-8; check() is called now and then; inner: it is part of another page
 *     for number, address in page.sheets(width, height): page.sheet(number, css)
 *     height = page.layout(width, height, plain, no_pictures)
 *     text = page.drawing()                    # for the text of a "drawing": see WINDOWS.md
 */
#include <string.h>

#include "py/runtime.h"
#include "py/objstr.h"
#include "py/cstack.h"
#include "port.h"
#include "web.h"
#include "webjs.h"

/* ---- memory: outside of what is searched for garbage, so that a large page doesn't make that slow ---- */
struct block { struct block *next; size_t size; };
enum { PIECE = 64 << 10 };

struct fonts_obj { mp_obj_base_t base; mp_obj_t data; struct fonts fonts; };
struct page {
    mp_obj_base_t base;
    mp_obj_t data, fonts, check, sheets, host;  /* what the page points into, or calls */
    bool busy, styled, laid, sized, worker;
    uint32_t looked;
    struct web w;
};

static size_t inners;                           /* what all pages inside of others have */

void *web_alloc(struct web *w, size_t size) {
    struct arena *a = &w->arenas[w->arena];
    size = (size + 7) & ~(size_t)7;
    if (size > MAX_WEB) mp_raise_type(&mp_type_MemoryError);
#ifdef PLANPI_HOST
    size_t piece = size;                        /* each on its own, for the checker */
    a->at = a->end = NULL;
#else
    size_t piece = size > PIECE / 4 ? size : PIECE;
#endif
    if ((size_t)(a->end - a->at) < size || !a->at) {
        struct block *b = w->used + piece > (w->inner ? MAX_INNER : MAX_WEB) || (w->inner && inners + piece > MAX_INNERS) ? NULL : program_heap_alloc(sizeof *b + piece);
        if (!b) mp_raise_type(&mp_type_MemoryError);
        memset(b + 1, 0, piece);
        b->next = a->blocks;
        b->size = piece;
        a->blocks = b;
        w->used += piece;
        if (w->inner) inners += piece;
        if (piece == size && piece != PIECE) return b + 1;     /* what is left in the one before can still be used */
        a->at = (char *)(b + 1);
        a->end = a->at + piece;
    }
    void *out = a->at;
    a->at += size;
    return out;
}
static void forget(struct web *w, int arena) {
    struct arena *a = &w->arenas[arena];
    while (a->blocks) {
        struct block *b = a->blocks;
        a->blocks = b->next;
        w->used -= b->size;
        if (w->inner) inners -= b->size;
        program_heap_free(b);
    }
    a->at = a->end = NULL;
}
void web_free(struct web *w) { for (int i = 0; i < 4; i++) forget(w, i); }
void web_rewind(struct web *w) {
    struct arena *a = &w->arenas[3];
    struct block *b = a->blocks;
#ifndef PLANPI_HOST
    if (b && !b->next && b->size == PIECE) {    /* the usual case: the same block again */
        memset(b + 1, 0, a->at - (char *)(b + 1));
        a->at = (char *)(b + 1);
        return;
    }
#endif
    if (b) forget(w, 3);
}

void *web_grow(struct web *w, void *old, int *room, int count, size_t size) {
    if (count <= *room) return old;
    int more = *room * 2 > count ? *room * 2 : count < 8 ? 8 : count;
    void *out = web_alloc(w, more * size);
    if (*room) memcpy(out, old, *room * size);
    *room = more;
    return out;
}

void web_tick(struct web *w) {
    if (++w->work < 2000) return;
    w->work = 0;
    struct page *p = w->owner;
    uint32_t now = uptime_ticks();
    if (now - p->looked < TIMER_HZ / 10) return;
    p->looked = now;
    mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
    if (p->check != mp_const_none) mp_call_function_0(p->check);
}
void web_stack(void) { mp_cstack_check(); }

/* ---- Fonts(list of the 12 files): sans, serif and mono; each: plain, bold, italic, both ---- */
extern const mp_obj_type_t web_type_fonts, web_type_page;

static mp_obj_t fonts_make_new(const mp_obj_type_t *type, size_t n, size_t kw, const mp_obj_t *args) {
    size_t count;
    mp_obj_t *files;
    mp_arg_check_num(n, kw, 1, 1, false);
    mp_obj_get_array(args[0], &count, &files);
    if (count != 12) mp_raise_ValueError(MP_ERROR_TEXT("12 fonts are needed"));
    struct fonts_obj *f = m_malloc0(sizeof *f);
    f->base.type = type;
    f->data = mp_obj_new_tuple(count, files);
    for (int i = 0; i < 12; i++) {
        size_t len;
        if (!mp_obj_is_type(files[i], &mp_type_bytes)) mp_raise_TypeError(MP_ERROR_TEXT("bytes are needed"));
        const uint8_t *data = (const uint8_t *)mp_obj_str_get_data(files[i], &len);
        if (!font_open(&f->fonts.f[i], data, len) || f->fonts.f[i].units < 1) mp_raise_ValueError(MP_ERROR_TEXT("not a font"));
    }
    return MP_OBJ_FROM_PTR(f);
}
MP_DEFINE_CONST_OBJ_TYPE(web_type_fonts, MP_QSTR_Fonts, MP_TYPE_FLAG_NONE, make_new, fonts_make_new);

/* ---- Page ---- */
static bool limited(void) {                     /* a mistake in here must not give a page all that its reader may do */
#ifdef PLANPI_HOST
    return true;
#else
    return program->limits != NULL;
#endif
}

static struct page *page_of(mp_obj_t self) {
    struct page *p = MP_OBJ_TO_PTR(self);
    if (p->busy) mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("the page is being worked on"));
    if (!p->w.root) mp_raise_ValueError(MP_ERROR_TEXT("this page is closed"));
    if (p->w.dirty) { web_sync(&p->w); p->styled = false; }
    return p;
}
static struct page *laid_page(mp_obj_t self) {
    struct page *p = page_of(self);
    if (!p->laid) mp_raise_ValueError(MP_ERROR_TEXT("layout() comes first"));
    return p;
}
static struct node *node_of(struct page *p, mp_obj_t number) {
    int n = mp_obj_get_int(number);
    if (n < 0 || n >= p->w.node_count) mp_raise_type_arg(&mp_type_IndexError, number);
    return p->w.nodes[n];
}
static mp_obj_t text_of(struct str s) { return mp_obj_new_str(s.p, s.n); }

/* The same bytes, or a copy with a ? for each that is no UTF-8: all that comes out of a page is a str. */
static mp_obj_t only_utf8(mp_obj_t data) {
    size_t len;
    const uint8_t *s = (const uint8_t *)mp_obj_str_get_data(data, &len), *end = s + len;
    uint8_t *copy = NULL;
    vstr_t v;
    for (const uint8_t *p = s; p < end;) {
        int n = *p < 0x80 ? 1 : *p >= 0xC2 && *p < 0xE0 ? 2 : *p >= 0xE0 && *p < 0xF0 ? 3 : *p >= 0xF0 && *p < 0xF5 ? 4 : 0, i = 1;
        while (i < n && p + i < end && (p[i] & 0xC0) == 0x80) i++;
        if (n && i == n) { p += n; continue; }
        if (!copy) { vstr_init_len(&v, len); copy = (uint8_t *)memcpy(v.buf, s, len); }
        copy[p++ - s] = '?';
    }
    return copy ? mp_obj_new_bytes_from_vstr(&v) : data;
}

static mp_obj_t page_make_new(const mp_obj_type_t *type, size_t n, size_t kw, const mp_obj_t *args) {
    mp_arg_check_num(n, kw, 2, 5, false);
    if (!limited()) mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("only programs with limits may read pages"));
    if (!mp_obj_is_type(args[0], &mp_type_bytes) || !mp_obj_is_type(args[1], &web_type_fonts)) mp_raise_TypeError(MP_ERROR_TEXT("bytes and Fonts are needed"));
    struct page *p = mp_obj_malloc_with_finaliser(struct page, type);
    memset((char *)p + sizeof p->base, 0, sizeof *p - sizeof p->base);
    p->data = only_utf8(args[0]);
    p->fonts = args[1];
    p->check = n > 2 ? args[2] : mp_const_none;
    p->host = mp_const_none;
    p->w.scripting = n > 3 && mp_obj_is_true(args[3]);
    p->w.inner = n > 4 && mp_obj_is_true(args[4]);
    p->sheets = mp_obj_new_list(0, NULL);
    p->looked = uptime_ticks();
    struct web *w = &p->w;
    w->owner = p;
    w->fonts = &((struct fonts_obj *)MP_OBJ_TO_PTR(args[1]))->fonts;
    size_t len;
    const char *data = mp_obj_str_get_data(p->data, &len);
    if (len > 16 << 20) mp_raise_type(&mp_type_MemoryError);
    p->busy = true;
    web_parse(w, data, len);
    for (int i = 0; i < w->sheet_count; i++) if (w->sheets[i].there) i += web_find_imports(w, i);
    for (int i = 0; i < w->node_count; i++) if (w->nodes[i]->tag == T_img) w->nodes[i]->url = web_url(w, web_picture_address(w->nodes[i]));
    p->busy = false;
    return MP_OBJ_FROM_PTR(p);
}

static mp_obj_t page_close(mp_obj_t self) {
    struct page *p = MP_OBJ_TO_PTR(self);
    p->laid = false;
    p->w.root = NULL;
    web_js_close(&p->w);
    web_free(&p->w);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(close_obj, page_close);

/* sheets(width, height): [(number, address)] of the style sheets that are missing */
static mp_obj_t page_sheets(mp_obj_t self, mp_obj_t width, mp_obj_t height) {
    struct page *p = page_of(self);
    struct web *w = &p->w;
    int old_w = w->width, old_h = w->height;
    w->width = MAX(1, MIN(mp_obj_get_int(width), 10000));
    w->height = MAX(1, MIN(mp_obj_get_int(height), 10000));
    if (w->width != old_w || w->height != old_h) p->styled = false;         /* the layout there is can be used until the next */
    mp_obj_t out = mp_obj_new_list(0, NULL);
    for (int i = 0; i < w->sheet_count; i++) {
        const struct sheet *s = &w->sheets[i];
        if (s->there || s->off || !web_condition(w, s->media)) continue;
        mp_obj_t t[2] = { MP_OBJ_NEW_SMALL_INT(s->id), text_of(s->href) };
        mp_obj_list_append(out, mp_obj_new_tuple(2, t));
    }
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_3(sheets_obj, page_sheets);

/* sheet(number, data): what is in a style sheet; None if it can't be had. It may ask for more of them.
 * Returns the node of its <link>, or -1. */
static mp_obj_t page_sheet(mp_obj_t self, mp_obj_t number, mp_obj_t data) {
    struct page *p = page_of(self);
    struct web *w = &p->w;
    int id = mp_obj_get_int(number), at = -1;
    for (int i = 0; i < w->sheet_count; i++) if (w->sheets[i].id == id) at = i;
    if (at < 0 || w->sheets[at].there) return mp_const_none;
    w->sheets[at].there = true;
    w->sheets[at].data = (struct str){ "", 0 };
    mp_obj_t of = MP_OBJ_NEW_SMALL_INT(w->sheets[at].node ? w->sheets[at].node->number : -1);
    if (data == mp_const_none) return of;
    size_t len;
    if (!mp_obj_is_type(data, &mp_type_bytes)) mp_raise_TypeError(MP_ERROR_TEXT("bytes are needed"));
    data = only_utf8(data);
    const char *s = mp_obj_str_get_data(data, &len);
    if (len > 8 << 20) return of;
    if (len > 2 && !memcmp(s, "\xef\xbb\xbf", 3)) { s += 3; len -= 3; }
    mp_obj_list_append(p->sheets, data);
    p->styled = false;
    w->arena = 0;
    w->sheets[at].data = (struct str){ s, len };
    web_find_imports(w, at);
    return of;
}
static MP_DEFINE_CONST_FUN_OBJ_3(sheet_obj, page_sheet);

/* layout(width, height, plain, no_pictures): places everything; returns the height */
static void lay_out(struct page *p) {
    struct web *w = &p->w;
    bool was = p->busy;
    if (w->dirty) { web_sync(w); p->styled = false; }
    p->laid = false;
    p->busy = true;
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        w->pending = NULL;
        w->items = NULL;
        w->item_count = w->item_room = w->pending_count = w->pending_room = 0;
        forget(w, 2);
        if (!p->styled) {
            w->rules = NULL;
            forget(w, 1);
            w->arena = 1;
            w->styles = w->extras = 0;
            web_style(w);
            p->styled = true;
        }
        for (int i = 0; i < w->order_count; i++) {
            struct node *e = w->order[i];
            if (e->tag != T_img || !e->url) continue;
            const struct url *u = &w->urls[e->url];
            e->picture = w->no_pictures ? 2 : u->state;
            e->pic_w = u->w;
            e->pic_h = u->h;
        }
        w->arena = 2;
        web_layout(w);
        w->arena = 0;
        for (int i = 0; i < w->item_count; i++) if (w->items[i].kind == I_PICTURE) w->items[i].url = web_url(w, w->items[i].text);
        p->laid = true;
        p->busy = was;
        nlr_pop();
    } else {
        w->arena = 0;
        p->busy = was;
        if (!p->styled) for (int i = 0; i < w->node_count; i++) w->nodes[i]->style = NULL;      /* some may be of the ones before, which are gone */
        nlr_jump(nlr.ret_val);
    }
}
void web_lay_out(struct web *w) {               /* for scripts that ask where something is */
    struct page *p = w->owner;
    if (p->sized && (w->dirty || !p->styled || !p->laid)) lay_out(p);
}
static mp_obj_t page_layout(size_t n, const mp_obj_t *args) {
    struct page *p = page_of(args[0]);
    struct web *w = &p->w;
    int width = MAX(50, MIN(mp_obj_get_int(args[1]), 10000)), height = MAX(50, MIN(mp_obj_get_int(args[2]), 10000));
    bool plain = n > 3 && mp_obj_is_true(args[3]), none = n > 4 && mp_obj_is_true(args[4]);
    if (width != w->width || height != w->height || plain != w->plain) p->styled = false;
    w->width = width;
    w->height = height;
    w->plain = plain;
    w->no_pictures = none;
    p->sized = true;
    lay_out(p);
    return MP_OBJ_NEW_SMALL_INT(w->total);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(layout_obj, 3, 5, page_layout);

/* ---- pictures: which part of one is where ---- */
struct shot { int x, y, w, h, full_w, full_h, off_x, off_y; };
static int whole(float v) { return v > 1e6f ? 1000000 : v < -1e6f ? -1000000 : (int)(v < 0 ? v - 0.5f : v + 0.5f); }
static float of_length(struct len l, float full) { return l.px + l.pct * full / 100; }

static int shots_of(const struct web *w, const struct item *t, struct shot *out, int most) {
    const struct style *s = t->node->style;
    if (t->kind == I_SVG) { *out = (struct shot){ t->x, t->y, t->w, t->h, t->full_w ? t->full_w : t->w, t->full_w ? t->full_h : t->h, t->off_x, t->off_y }; return out->full_w <= 2000 && out->full_h <= 2000; }
    const struct url *u = &w->urls[t->url];
    if (!t->url || u->state != 1 || !s) return 0;
    float bw = t->full_w ? t->full_w : t->w, bh = t->full_w ? t->full_h : t->h, tw = u->w, th = u->h, x = 0, y = 0;
    bool repeat = false;
    if (t->size) {
        if (s->image_fit == FIT_COVER || s->image_fit == FIT_CONTAIN) {
            float a = bw / tw, b = bh / th, k = (a > b) == (s->image_fit == FIT_COVER) ? a : b;
            tw *= k;
            th *= k;
        } else {
            float ratio = tw / th;
            bool set_w = s->image_w.kind == L_SET, set_h = s->image_h.kind == L_SET;
            if (set_w) tw = of_length(s->image_w, bw);
            if (set_h) th = of_length(s->image_h, bh);
            if (set_w && !set_h) th = tw / ratio;
            if (set_h && !set_w) tw = th * ratio;
            if (u->loose && !set_w && !set_h) { tw = bw / bh > ratio ? bh * ratio : bw; th = tw / ratio; }
        }
        x = (bw - tw) * s->image_x / 100 + s->image_px;
        y = (bh - th) * s->image_y / 100 + s->image_py;
        repeat = s->image_repeat;
    } else if (s->fit == FIT_COVER || s->fit == FIT_CONTAIN) {
        float a = bw / tw, b = bh / th, k = (a > b) == (s->fit == FIT_COVER) ? a : b;
        tw *= k;
        th *= k;
        x = (bw - tw) / 2;
        y = (bh - th) / 2;
    } else { tw = bw; th = bh; }
    int iw = whole(tw), ih = whole(th), ix = whole(x), iy = whole(y), count = 0;
    if (iw < 1 || ih < 1 || iw > 4096 || ih > 4096) return 0;
    int nx = 1, ny = 1;
    if (repeat) {
        ix %= iw; if (ix > 0) ix -= iw;
        iy %= ih; if (iy > 0) iy -= ih;
        nx = (whole(bw) - ix + iw - 1) / iw;
        ny = (whole(bh) - iy + ih - 1) / ih;
        if (nx > most || ny > most || nx * ny > most) return 0;
    }
    for (int r = 0; r < ny; r++)
        for (int c = 0; c < nx; c++) {
            int left = ix + c * iw, top = iy + r * ih, a = MAX(left, t->off_x), b = MAX(top, t->off_y), d = MIN(left + iw, t->off_x + t->w), e = MIN(top + ih, t->off_y + t->h);
            if (a >= d || b >= e) continue;
            out[count++] = (struct shot){ t->x + a - t->off_x, t->y + b - t->off_y, d - a, e - b, iw, ih, a - left, b - top };
        }
    return count;
}
enum { TILES = 120 };
static void shot_name(vstr_t *v, const struct item *t, const struct shot *s) {
    vstr_printf(v, "%c%d-%dx%d-%dx%d-%d-%d-%06x.ppm", t->kind == I_SVG ? 's' : 'p', t->kind == I_SVG ? t->node->number : t->url, s->w, s->h, s->full_w, s->full_h, s->off_x, s->off_y,
                (unsigned)t->color & 0xFFFFFF);
}
static int top_of(const struct item *t) { return t->kind == I_TEXT ? t->y - t->size / 11 : t->y; }
static int bottom_of(const struct item *t) { return t->kind == I_TEXT ? t->y + t->size / 40 : t->y + t->h; }

/* shots(top, bottom): [(name, number, width, height, whole width, whole height, x, y, background)] of the pictures
 * there: the file that drawing() names, and which part of picture number it shows. An svg has the number -its node. */
static mp_obj_t page_shots(mp_obj_t self, mp_obj_t top_in, mp_obj_t bottom_in) {
    struct page *p = laid_page(self);
    int top = mp_obj_get_int(top_in), bottom = mp_obj_get_int(bottom_in);
    mp_obj_t out = mp_obj_new_list(0, NULL);
    struct shot *s = m_new(struct shot, TILES);
    for (int i = 0; i < p->w.item_count; i++) {
        const struct item *t = &p->w.items[i];
        if ((t->kind != I_PICTURE && t->kind != I_SVG) || t->y >= bottom || t->y + t->h <= top) continue;
        int n = shots_of(&p->w, t, s, TILES);
        for (int k = 0; k < n; k++) {
            if (s[k].y >= bottom || s[k].y + s[k].h <= top) continue;
            vstr_t v;
            vstr_init(&v, 48);
            shot_name(&v, t, &s[k]);
            mp_obj_t o[9] = { mp_obj_new_str_from_vstr(&v), MP_OBJ_NEW_SMALL_INT(t->kind == I_SVG ? -t->node->number : t->url) };
            const int values[7] = { s[k].w, s[k].h, s[k].full_w, s[k].full_h, s[k].off_x, s[k].off_y, t->color & 0xFFFFFF };
            for (int j = 0; j < 7; j++) o[j + 2] = MP_OBJ_NEW_SMALL_INT(values[j]);
            mp_obj_list_append(out, mp_obj_new_tuple(9, o));
        }
    }
    m_del(struct shot, s, TILES);
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_3(shots_obj, page_shots);

/* picture_at(x, y): (number, width, height) of the picture that is seen there, as in shots(); or None */
static mp_obj_t page_picture_at(mp_obj_t self, mp_obj_t x_in, mp_obj_t y_in) {
    struct page *p = laid_page(self);
    int x = mp_obj_get_int(x_in), y = mp_obj_get_int(y_in);
    for (int i = p->w.item_count - 1; i >= 0; i--) {
        const struct item *t = &p->w.items[i];
        if ((t->kind != I_PICTURE && t->kind != I_SVG) || (t->kind == I_PICTURE && !t->url) || x < t->x || x >= t->x + t->w || y < t->y || y >= t->y + t->h) continue;
        mp_obj_t o[3] = { MP_OBJ_NEW_SMALL_INT(t->kind == I_SVG ? -t->node->number : t->url), MP_OBJ_NEW_SMALL_INT(t->w), MP_OBJ_NEW_SMALL_INT(t->h) };
        return mp_obj_new_tuple(3, o);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(picture_at_obj, page_picture_at);

/* pictures(top, bottom): [(number, address, node, width, y)] of those there of which nothing is known yet */
static mp_obj_t page_pictures(mp_obj_t self, mp_obj_t top_in, mp_obj_t bottom_in) {
    struct page *p = laid_page(self);
    struct web *w = &p->w;
    int top = mp_obj_get_int(top_in), bottom = mp_obj_get_int(bottom_in);
    mp_obj_t out = mp_obj_new_list(0, NULL);
    uint8_t *told = m_new0(uint8_t, w->url_count + 1);
    for (int i = 0; i < w->item_count && !w->no_pictures; i++) {
        const struct item *t = &w->items[i];
        if (t->kind != I_PICTURE || !t->url || t->y >= bottom || t->y + t->h <= top || told[t->url] || w->urls[t->url].state) continue;
        told[t->url] = 1;
        mp_obj_t o[5] = { MP_OBJ_NEW_SMALL_INT(t->url), text_of(w->urls[t->url].address), MP_OBJ_NEW_SMALL_INT(t->size ? -1 : t->node->number),
                          MP_OBJ_NEW_SMALL_INT(t->full_w ? t->full_w : t->w), MP_OBJ_NEW_SMALL_INT(t->y) };
        mp_obj_list_append(out, mp_obj_new_tuple(5, o));
    }
    m_del(uint8_t, told, w->url_count + 1);
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_3(pictures_obj, page_pictures);

/* unsized(): the same for all on which the places of other things depend */
static mp_obj_t page_unsized(mp_obj_t self) {
    struct page *p = laid_page(self);
    struct web *w = &p->w;
    mp_obj_t out = mp_obj_new_list(0, NULL);
    uint8_t *told = m_new0(uint8_t, w->url_count + 1);
    for (int i = 0; i < w->order_count && !w->no_pictures; i++) {
        struct node *e = w->order[i];
        if (e->tag != T_img || !e->url || !e->style || told[e->url] || w->urls[e->url].state || web_sized(w, e)) continue;
        bool shown = true;
        for (const struct node *up = e->parent; up; up = up->parent) shown &= up->style != NULL;
        if (!shown) continue;
        told[e->url] = 1;
        mp_obj_t o[5] = { MP_OBJ_NEW_SMALL_INT(e->url), text_of(w->urls[e->url].address), MP_OBJ_NEW_SMALL_INT(e->number), MP_OBJ_NEW_SMALL_INT(0), MP_OBJ_NEW_SMALL_INT(-1) };
        mp_obj_list_append(out, mp_obj_new_tuple(5, o));
    }
    m_del(uint8_t, told, w->url_count + 1);
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_1(unsized_obj, page_unsized);

/* picture(number, width, height[, loose]): how large it is; 0, 0: it can't be had; loose: that is only its shape. Returns whether the page needs a new layout. */
static mp_obj_t page_picture(size_t n, const mp_obj_t *args) {
    struct page *p = page_of(args[0]);
    struct web *w = &p->w;
    int number = mp_obj_get_int(args[1]), width = mp_obj_get_int(args[2]), height = mp_obj_get_int(args[3]);
    if (number < 1 || number >= w->url_count) mp_raise_type_arg(&mp_type_IndexError, args[1]);
    bool there = width > 0 && height > 0 && width < 30000 && height < 30000, change = false;
    w->urls[number].state = there ? 1 : 2;
    w->urls[number].w = there ? width : 0;
    w->urls[number].h = there ? height : 0;
    w->urls[number].loose = n > 4 && mp_obj_is_true(args[4]);
    for (int i = 0; i < w->order_count && !w->no_pictures; i++) {
        struct node *e = w->order[i];
        if (e->tag != T_img || e->url != number) continue;
        int a, b, c, d;
        web_picture_box(w, e, &a, &b);
        e->picture = w->urls[number].state;
        e->pic_w = w->urls[number].w;
        e->pic_h = w->urls[number].h;
        web_picture_box(w, e, &c, &d);
        change |= a - c > 2 || c - a > 2 || b - d > 2 || d - b > 2;     /* less isn't worth it */
    }
    return mp_obj_new_bool(change);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(picture_obj, 4, 5, page_picture);

/* svg(node): (data, color, fill). What it uses from another svg on the page is put after it. */
static mp_obj_t page_svg(mp_obj_t self, mp_obj_t node) {
    struct page *p = page_of(self);
    const struct node *e = node_of(p, node);
    if (e->tag != T_svg) mp_raise_ValueError(MP_ERROR_TEXT("this is no svg"));
    vstr_t v;
    vstr_init(&v, e->text.n + 16);
    vstr_add_strn(&v, e->text.p, e->text.n);
    const char *at = e->text.p, *end = at + e->text.n;
    for (int n = 0; n < 4 && end - at > 8 && (at = memchr(at, 'h', end - at - 7)); at++) {
        if (memcmp(at, "href=", 5) || at[6] != '#') continue;
        const char *id = at + 7, *close = memchr(id, at[5], end - id);
        if (!close || close == id) continue;
        int size = close - id;
        n++;
        for (int i = 0; i < p->w.order_count; i++) {
            const struct node *o = p->w.order[i];
            if (o->tag != T_svg || o == e || o->text.n > 400000) continue;
            bool found = false;
            for (const char *q = o->text.p, *to = q + o->text.n; !found && to - q > size + 5 && (q = memchr(q, 'i', to - q - size - 4)); q++) found = !memcmp(q, "id=", 3) && !memcmp(q + 4, id, size) && q[4 + size] == q[3];
            if (found) { vstr_add_strn(&v, o->text.p, o->text.n); break; }
        }
    }
    const struct style *s = e->style;
    mp_obj_t o[3] = { mp_obj_new_bytes_from_vstr(&v), MP_OBJ_NEW_SMALL_INT(s ? (s->fill ? s->fill : s->color) & 0xFFFFFF : 0), MP_OBJ_NEW_SMALL_INT(s ? s->fill & 0xFFFFFF : 0) };
    return mp_obj_new_tuple(3, o);
}
static MP_DEFINE_CONST_FUN_OBJ_2(svg_obj, page_svg);

/* ---- what is seen ---- */
static bool within(const struct node *e, const struct node *around) {
    while (e && e != around) e = e->parent;
    return e != NULL;
}
static void put_fill(vstr_t *v, int x, int y, int w, int h, uint32_t color, int round) {
    vstr_printf(v, "fill %d %d %d %d #%06x", x, y, w, h, (unsigned)color & 0xFFFFFF);
    if (color >> 24 && color >> 24 < 255) vstr_printf(v, "%02x", (unsigned)(color >> 24));
    vstr_printf(v, round ? " %d\n" : "\n", round);
}
static const char *const font_names[12] = { "sans", "sans-bold", "sans-italic", "sans-bold-italic", "serif", "serif-bold", "serif-italic", "serif-bold-italic",
                                            "mono", "mono-bold", "mono-italic", "mono-bold-italic" };

/* drawing([node]): all of the page as the text of a "drawing", with a frame around what is in node */
static const struct node *paragraph(const struct node *e) {     /* the box that a text stands in */
    while (e->parent && (!e->tag || !e->style || e->style->display == D_INLINE || e->style->display == D_CONTENTS)) e = e->parent;
    return e;
}
/* Whether a text doesn't go on where the one before stopped: another box, or a <br> between them. */
static bool begins(const struct web *w, const struct node *before, const struct node *e) {
    if (!before || paragraph(before) != paragraph(e)) return true;
    for (int i = before->at + 1; i < e->at && i < w->order_count; i++) if (w->order[i]->tag == T_br) return true;
    const struct style *s = paragraph(e)->style;
    return s && s->white == WS_PRE;
}
static struct node *active(struct node *e);
static void put_hand(vstr_t *v, const struct item *t) {         /* where a click does something, and the address of a link */
    const struct node *e = active(t->node);
    bool seen = t->kind == I_FILL || t->kind == I_TEXT || t->kind == I_PICTURE || t->kind == I_SVG || t->kind == I_FIELD;
    if (!seen || !e || e->tag == T_label || e->tag == T_textarea || t->w < 1) return;
    if (e->tag == T_input) {
        struct str type = web_get(e, A_type);
        static const char *const kinds[] = { "submit", "button", "reset", "image", "checkbox", "radio" };
        int i = 0;
        while (i < 6 && !web_is(type, kinds[i])) i++;
        if (i == 6) return;
    }
    int top = top_of(t);
    vstr_printf(v, "hand %d %d %d %d ", t->x, top, t->w, bottom_of(t) - top);
    struct str to = web_trim(web_get(e, A_href));
    if (to.n <= 2000) for (int i = 0; i < to.n; i++) if ((uint8_t)to.p[i] >= 32) vstr_add_byte(v, to.p[i]);
    vstr_add_byte(v, '\n');
}

static mp_obj_t page_drawing(size_t n, const mp_obj_t *args) {
    struct page *p = laid_page(args[0]);
    struct web *w = &p->w;
    const struct node *marked = n > 1 && args[1] != mp_const_none ? node_of(p, args[1]) : NULL;
    vstr_t v;
    vstr_init(&v, 1024 + w->item_count * 48);
    struct shot *s = m_new(struct shot, TILES);
    const struct node *before = NULL;
    for (int i = 0; i < w->item_count; i++) {
        const struct item *t = &w->items[i];
        put_hand(&v, t);
        switch (t->kind) {
        case I_FILL: put_fill(&v, t->x, t->y, t->w, t->h, t->color, t->size); break;
        case I_TEXT:
            if (!t->text.n) break;
            if (begins(w, before, t->node)) vstr_add_str(&v, "new\n");
            before = t->node;
            vstr_printf(&v, "text %d %d %d %s #%06x ", t->x, t->y, t->size, font_names[t->font], (unsigned)t->color & 0xFFFFFF);
            vstr_add_strn(&v, t->text.p, t->text.n);
            vstr_add_byte(&v, '\n');
            break;
        case I_PICTURE: case I_SVG:
            for (int k = 0, count = shots_of(w, t, s, TILES); k < count; k++) {
                vstr_printf(&v, "picture %d %d %d %d ", s[k].x, s[k].y, s[k].w, s[k].h);
                shot_name(&v, t, &s[k]);
                vstr_add_byte(&v, '\n');
            }
            break;
        case I_FIELD: {
            struct str type = web_get(t->node, A_type);
            bool radio = web_is(type, "radio");
            if (!radio && !web_is(type, "checkbox")) break;
            put_fill(&v, t->x, t->y, t->w, t->h, 0x707884, radio ? t->w / 2 : 3);
            put_fill(&v, t->x + 1, t->y + 1, t->w - 2, t->h - 2, 0xFFFFFF, radio ? t->w / 2 - 1 : 2);
            if (t->node->on) put_fill(&v, t->x + 4, t->y + 4, t->w - 8, t->h - 8, 0x1A4FC0, radio ? t->w / 2 - 4 : 1);
            break;
        }
        }
    }
    m_del(struct shot, s, TILES);
    for (int i = 0; marked && i < w->item_count; i++) {
        const struct item *t = &w->items[i];
        if ((t->kind != I_TEXT && t->kind != I_PICTURE && t->kind != I_SVG && t->kind != I_FIELD) || !within(t->node, marked)) continue;
        int x = t->x - 2, y = top_of(t) - 2, width = t->w + 4, height = bottom_of(t) - top_of(t) + 4;
        put_fill(&v, x, y, width, 2, 0xF08000, 0);
        put_fill(&v, x, y + height - 2, width, 2, 0xF08000, 0);
        put_fill(&v, x, y, 2, height, 0xF08000, 0);
        put_fill(&v, x + width - 2, y, 2, height, 0xF08000, 0);
    }
    return mp_obj_new_str_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(drawing_obj, 1, 2, page_drawing);

/* background(): the color of the whole page */
static mp_obj_t page_background(mp_obj_t self) {
    struct page *p = laid_page(self);
    const struct style *root = p->w.root->style, *body = p->w.body->style;
    return MP_OBJ_NEW_SMALL_INT((root && root->has_back ? root->back : body && body->has_back ? body->back : 0xFFFFFF) & 0xFFFFFF);
}
static MP_DEFINE_CONST_FUN_OBJ_1(background_obj, page_background);

/* fields(): [(node, x, y, width, height, kind)] of those the user can type in */
static mp_obj_t page_fields(mp_obj_t self) {
    struct page *p = laid_page(self);
    mp_obj_t out = mp_obj_new_list(0, NULL);
    for (int i = 0; i < p->w.item_count; i++) {
        const struct item *t = &p->w.items[i];
        if (t->kind != I_FIELD) continue;
        struct str type = web_get(t->node, A_type);
        const char *kind = t->node->tag == T_textarea ? "textarea" : web_is(type, "password") ? "password" : "text";
        static const char *const others[] = { "checkbox", "radio", "range", "color", "file", "image", NULL };
        int k = 0;
        while (others[k] && !web_is(type, others[k])) k++;
        if (others[k] && t->node->tag != T_textarea) continue;
        mp_obj_t o[6] = { MP_OBJ_NEW_SMALL_INT(t->node->number), MP_OBJ_NEW_SMALL_INT(t->x), MP_OBJ_NEW_SMALL_INT(t->y), MP_OBJ_NEW_SMALL_INT(t->w), MP_OBJ_NEW_SMALL_INT(t->h),
                          mp_obj_new_str(kind, strlen(kind)) };
        mp_obj_list_append(out, mp_obj_new_tuple(6, o));
    }
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_1(fields_obj, page_fields);

/* frames(): [(node, x, y, width, height, whole width, whole height)] of all <iframe>, in the order of the page: the part
 * that is seen, and how large it is without what is cut off. A width of 0: it is there, but not shown. */
static mp_obj_t page_frames(mp_obj_t self) {
    struct page *p = laid_page(self);
    struct web *w = &p->w;
    mp_obj_t out = mp_obj_new_list(0, NULL);
    for (int i = 0; i < w->order_count; i++) {
        const struct node *e = w->order[i];
        if (e->tag != T_iframe) continue;
        const struct item *t = NULL;
        for (int k = 0; k < w->item_count && !t; k++) if (w->items[k].kind == I_FRAME && w->items[k].node == e) t = &w->items[k];
        const int v[7] = { e->number, t ? t->x : 0, t ? t->y : 0, t ? t->w : 0, t ? t->h : 0, t ? t->full_w ? t->full_w : t->w : 0, t ? t->full_w ? t->full_h : t->h : 0 };
        mp_obj_t o[7];
        for (int k = 0; k < 7; k++) o[k] = MP_OBJ_NEW_SMALL_INT(v[k]);
        mp_obj_list_append(out, mp_obj_new_tuple(7, o));
        size_t count;
        mp_obj_t *all;
        mp_obj_get_array(out, &count, &all);
        if (count == 60) break;
    }
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_1(frames_obj, page_frames);

/* ---- what the user can click ---- */
static struct node *active(struct node *e) {
    for (; e; e = e->parent) {
        if ((e->tag == T_a || e->tag == T_area) && web_attr(e, A_href)) return e;
        if (e->tag == T_button || e->tag == T_input || e->tag == T_select || e->tag == T_textarea || e->tag == T_summary || e->tag == T_label) return e;
        if (e->clicks && e->box[3] < 200) return e;     /* a script waits for clicks there; more than this is only a place to collect them */
    }
    return NULL;
}
/* hit(x, y): the node of the link, button, ... there, or -1 */
static mp_obj_t page_hit(mp_obj_t self, mp_obj_t x_in, mp_obj_t y_in) {
    struct page *p = laid_page(self);
    int x = mp_obj_get_int(x_in), y = mp_obj_get_int(y_in);
    for (int i = p->w.item_count - 1; i >= 0; i--) {
        const struct item *t = &p->w.items[i];
        if (x < t->x || x >= t->x + t->w || y < top_of(t) || y >= bottom_of(t)) continue;
        struct node *e = active(t->node);
        if (e) return MP_OBJ_NEW_SMALL_INT(e->number);
    }
    return MP_OBJ_NEW_SMALL_INT(-1);
}
static MP_DEFINE_CONST_FUN_OBJ_3(hit_obj, page_hit);

/* links(): [(node, y)] of all that Tab goes to, in the order of the page */
static mp_obj_t page_links(mp_obj_t self) {
    struct page *p = laid_page(self);
    mp_obj_t out = mp_obj_new_list(0, NULL);
    uint8_t *told = m_new0(uint8_t, p->w.node_count);
    for (int i = 0; i < p->w.item_count; i++) {
        const struct item *t = &p->w.items[i];
        if (t->kind != I_TEXT && t->kind != I_PICTURE && t->kind != I_SVG && t->kind != I_FIELD) continue;
        const struct node *e = active(t->node);
        if (!e || e->tag == T_label || e->tag == T_textarea || told[e->number]) continue;
        told[e->number] = 1;
        mp_obj_t o[2] = { MP_OBJ_NEW_SMALL_INT(e->number), MP_OBJ_NEW_SMALL_INT(top_of(t)) };
        mp_obj_list_append(out, mp_obj_new_tuple(2, o));
    }
    m_del(uint8_t, told, p->w.node_count);
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_1(links_obj, page_links);

/* find(name): where the element with this id begins, or -1; "<main>": the first with this tag */
static mp_obj_t page_find(mp_obj_t self, mp_obj_t name_in) {
    struct page *p = laid_page(self);
    struct web *w = &p->w;
    size_t len;
    const char *s = mp_obj_str_get_data(name_in, &len);
    struct str name = { s, len };
    int tag = len > 2 && *s == '<' && s[len - 1] == '>' ? web_find_name(w, s + 1, len - 2) : 0;
    for (int i = 0; i < w->order_count; i++) {
        const struct node *e = w->order[i];
        if (!e->tag) continue;
        if (tag) { if (e->tag != tag) continue; }
        else {
            struct str a = web_get(e, A_id), b = e->tag == T_a ? web_get(e, A_name) : (struct str){ 0 };
            if (!len || !((a.n == name.n && !memcmp(a.p, name.p, a.n)) || (b.n == name.n && !memcmp(b.p, name.p, b.n)))) continue;
        }
        int inside = FAR, after = FAR;
        for (int k = 0; k < w->item_count; k++) {
            const struct item *t = &w->items[k];
            if (t->node->at < i) continue;
            if (within(t->node, e)) inside = MIN(inside, top_of(t)); else after = MIN(after, top_of(t));
        }
        int y = inside < FAR ? inside : after;
        return MP_OBJ_NEW_SMALL_INT(y < FAR ? MAX(y, 0) : -1);
    }
    return MP_OBJ_NEW_SMALL_INT(-1);
}
static MP_DEFINE_CONST_FUN_OBJ_2(find_obj, page_find);

/* ---- elements, by their number ---- */
/* info(): (title, base, refresh, cut) */
static mp_obj_t page_info(mp_obj_t self) {
    struct page *p = page_of(self);
    mp_obj_t o[4] = { text_of(p->w.title), text_of(p->w.base), text_of(p->w.refresh), mp_obj_new_bool(p->w.cut) };
    return mp_obj_new_tuple(4, o);
}
static MP_DEFINE_CONST_FUN_OBJ_1(info_obj, page_info);

static mp_obj_t page_tag(mp_obj_t self, mp_obj_t node) {
    struct page *p = page_of(self);
    const struct node *e = node_of(p, node);
    return e->tag ? text_of(p->w.names[e->tag].s) : MP_OBJ_NEW_QSTR(MP_QSTR_);
}
static MP_DEFINE_CONST_FUN_OBJ_2(tag_obj, page_tag);

/* get(node, name): an attribute, or None */
static mp_obj_t page_get(mp_obj_t self, mp_obj_t node, mp_obj_t name) {
    struct page *p = page_of(self);
    size_t len;
    const char *s = mp_obj_str_get_data(name, &len);
    int number = web_attribute_name(&p->w, s, len);
    const struct str *value = number ? web_attr(node_of(p, node), number) : NULL;
    return value ? text_of(*value) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(get_obj, page_get);

/* text(node): all the text in it */
static mp_obj_t page_text(mp_obj_t self, mp_obj_t node) {
    struct page *p = page_of(self);
    const struct node *e = node_of(p, node);
    vstr_t v;
    vstr_init(&v, 32);
    for (const struct node *c = e; c && v.len < 4 << 20;) {
        if (!c->tag) vstr_add_strn(&v, c->text.p, c->text.n);
        if (c->first) { c = c->first; continue; }
        while (c != e && !c->next) c = c->parent;
        c = c == e ? NULL : c->next;
    }
    return mp_obj_new_str_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_2(text_obj, page_text);

/* form(node): the number of its form or -1 */
static mp_obj_t page_form(mp_obj_t self, mp_obj_t node) {
    const struct node *e = node_of(page_of(self), node);
    return MP_OBJ_NEW_SMALL_INT(e->form ? e->form->number : -1);
}
static MP_DEFINE_CONST_FUN_OBJ_2(form_obj, page_form);

/* inputs(form): the numbers of all that belongs to it */
static mp_obj_t page_inputs(mp_obj_t self, mp_obj_t form_in) {
    struct page *p = page_of(self);
    const struct node *form = node_of(p, form_in);
    mp_obj_t out = mp_obj_new_list(0, NULL);
    for (int i = 0; i < p->w.order_count; i++) {
        const struct node *e = p->w.order[i];
        if (e->form == form && (e->tag == T_input || e->tag == T_select || e->tag == T_textarea || e->tag == T_button)) mp_obj_list_append(out, MP_OBJ_NEW_SMALL_INT(e->number));
    }
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_2(inputs_obj, page_inputs);

/* options(node): [(node, text, chosen, may be chosen)] of a select */
static mp_obj_t page_options(mp_obj_t self, mp_obj_t node) {
    struct page *p = page_of(self);
    const struct node *e = node_of(p, node);
    int count = 0;
    const struct node *chosen = web_option(e, &count);
    mp_obj_t out = mp_obj_new_list(0, NULL);
    for (int i = e->at + 1; i < p->w.order_count && p->w.order[i]->depth > e->depth; i++) {
        const struct node *c = p->w.order[i];
        if (c->tag != T_option) continue;
        mp_obj_t o[4] = { MP_OBJ_NEW_SMALL_INT(c->number), page_text(self, MP_OBJ_NEW_SMALL_INT(c->number)), mp_obj_new_bool(c == chosen), mp_obj_new_bool(!web_attr(c, A_disabled)) };
        mp_obj_list_append(out, mp_obj_new_tuple(4, o));
    }
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_2(options_obj, page_options);

/* on(node[, value]): whether a checkbox is on, an option chosen or a details open; or changes it */
static mp_obj_t page_on(size_t n, const mp_obj_t *args) {
    struct page *p = page_of(args[0]);
    struct node *e = node_of(p, args[1]);
    struct web *w = &p->w;
    if (e->tag == T_details) {
        const struct str *open = web_attr(e, A_open);
        if (n < 3) return mp_obj_new_bool(open != NULL);
        if (mp_obj_is_true(args[2]) == (open != NULL)) return mp_const_none;
        web_set(w, e, A_open, open ? NULL : &(struct str){ "", 0 });
        p->styled = false;
        return mp_const_none;
    }
    if (n < 3) return mp_obj_new_bool(e->on);
    bool on = mp_obj_is_true(args[2]);
    if (on && (e->tag == T_option || web_is(web_get(e, A_type), "radio"))) {   /* then the others are off */
        const struct node *select = e;
        while (select && select->tag != T_select) select = select->parent;
        struct str name = web_get(e, A_name);
        for (int i = 0; i < w->order_count; i++) {
            struct node *o = w->order[i];
            struct str other = web_get(o, A_name);
            if (e->tag == T_option ? o->tag == T_option && within(o, select) : o->tag == T_input && o->form == e->form && web_is(web_get(o, A_type), "radio") && other.n == name.n && !memcmp(other.p, name.p, name.n)) o->on = false;
        }
    }
    e->on = on;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(on_obj, 2, 3, page_on);

/* summary(node): the details it opens, or -1; label(node): what the label is for, or -1 */
static mp_obj_t page_about(mp_obj_t self, mp_obj_t node) {
    struct page *p = page_of(self);
    struct node *e = node_of(p, node);
    if (e->tag == T_summary) return MP_OBJ_NEW_SMALL_INT(e->parent && e->parent->tag == T_details ? e->parent->number : -1);
    int name = web_attribute_name(&p->w, "for", 3);
    struct str id = name ? web_get(e, name) : (struct str){ 0 };
    for (int i = id.n ? 0 : e->at + 1; i < p->w.order_count; i++) {
        const struct node *c = p->w.order[i];
        struct str other = web_get(c, A_id);
        if (!id.n && c->depth <= e->depth) break;
        if (id.n ? other.n == id.n && !memcmp(other.p, id.p, id.n) : c->tag == T_input || c->tag == T_select || c->tag == T_textarea) return MP_OBJ_NEW_SMALL_INT(c->number);
    }
    return MP_OBJ_NEW_SMALL_INT(-1);
}
static MP_DEFINE_CONST_FUN_OBJ_2(about_obj, page_about);

/* under(x, y): the innermost node there, whatever it is; -1: none. For scripts. */
static mp_obj_t page_under(mp_obj_t self, mp_obj_t x_in, mp_obj_t y_in) {
    struct page *p = laid_page(self);
    int x = mp_obj_get_int(x_in), y = mp_obj_get_int(y_in);
    struct node *e = p->w.body;
    for (int i = p->w.item_count - 1; i >= 0; i--) {
        const struct item *t = &p->w.items[i];
        if (x < t->x || x >= t->x + t->w || y < top_of(t) || y >= bottom_of(t)) continue;
        e = t->node;
        break;
    }
    for (struct node *c = e->last; c;) {        /* a part of it that shows nothing there itself */
        if (c->tag && c->boxed && c->style && x >= c->box[0] && x < c->box[0] + c->box[2] && y >= c->box[1] && y < c->box[1] + c->box[3]) { e = c; c = c->last; }
        else c = c->prev;
    }
    while (!e->tag && e->parent) e = e->parent;
    return MP_OBJ_NEW_SMALL_INT(e->number);
}
static MP_DEFINE_CONST_FUN_OBJ_3(under_obj, page_under);

/* ---- scripts: webjs.c ---- */
static mp_obj_t done(struct page *p, mp_obj_t out) {   /* what they raise waits until QuickJS has returned */
    p->busy = false;
    void *raised = web_js_raised(&p->w);
    if (raised) nlr_jump(raised);
    return out;
}
/* scripts(host, code): from now on the page can run them. code: what makes a document out of a tree, /lib/web/page.js;
 * host(kind, ...): called for all that a script wants from outside of the page; returns a str, bytes, an int or None. */
static mp_obj_t page_scripts(mp_obj_t self, mp_obj_t host, mp_obj_t code) {
    struct page *p = page_of(self);
    if (!p->w.scripting || p->w.js) mp_raise_ValueError(MP_ERROR_TEXT("not for this page"));
    size_t len;
    const char *s = mp_obj_str_get_data(code, &len);
    p->host = host;
    p->busy = true;
    return done(p, web_js_open(&p->w, &p->host, s, len));
}
static MP_DEFINE_CONST_FUN_OBJ_3(scripts_obj, page_scripts);

static struct page *running_page(mp_obj_t self) {
    struct page *p = page_of(self);
    if (!p->w.js || p->worker) mp_raise_ValueError(MP_ERROR_TEXT("scripts() comes first"));
    return p;
}
/* run(code, name, node, module): None, or what went wrong */
static mp_obj_t page_run(size_t n, const mp_obj_t *args) {
    struct page *p = running_page(args[0]);
    size_t len;
    const char *name = mp_obj_str_get_str(args[2]), *s;
    mp_obj_t code = only_utf8(args[1]);
    (void)n;
    s = mp_obj_str_get_data(code, &len);
    node_of(p, args[3]);
    int node = mp_obj_get_int(args[3]);
    p->busy = true;
    return done(p, web_js_run(&p->w, s, len, name, node, mp_obj_is_true(args[4])));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(run_obj, 5, 5, page_run);
/* call(what, ...): one of the functions of page.js, with numbers, strings, bytes and None */
static mp_obj_t page_call(size_t n, const mp_obj_t *args) {
    struct page *p = running_page(args[0]);
    const char *what = mp_obj_str_get_str(args[1]);
    p->busy = true;
    return done(p, web_js_call(&p->w, what, n - 2, args + 2));
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(call_obj, 2, 12, page_call);
/* A worker is a page that nobody sees and its scripts don't know, and it can stop in the middle of something.
 * worker(host, code): its first work is code, /lib/web/worker.js. host() may return ... if the answer comes later. */
static mp_obj_t page_worker(mp_obj_t self, mp_obj_t host, mp_obj_t code) {
    struct page *p = page_of(self);
    if (!p->w.scripting || p->w.js || !p->w.inner) mp_raise_ValueError(MP_ERROR_TEXT("not for this page"));
    size_t len;
    const char *s = mp_obj_str_get_data(code, &len);
    p->host = host;
    web_js_worker(&p->w, &p->host, s, len);
    p->worker = true;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(worker_obj, page_worker);
/* begin(code, name, module), begin_call(what, ...): its next work */
static mp_obj_t page_begin(size_t n, const mp_obj_t *args) {
    struct page *p = page_of(args[0]);
    size_t len;
    mp_obj_t code = only_utf8(args[1]);
    const char *name = mp_obj_str_get_str(args[2]), *s = mp_obj_str_get_data(code, &len);
    (void)n;
    web_js_begin(&p->w, s, len, name, mp_obj_is_true(args[3]));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(begin_obj, 4, 4, page_begin);
static mp_obj_t page_begin_call(size_t n, const mp_obj_t *args) {
    struct page *p = page_of(args[0]);
    web_js_begin_call(&p->w, mp_obj_str_get_str(args[1]), n - 2, args + 2);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(begin_call_obj, 2, 12, page_begin_call);
/* go(ms): works for about so long. Returns (0, ms until its next timer or -1): done; (1, _): not yet; (2, _): it waits for answer() */
static mp_obj_t page_go(mp_obj_t self, mp_obj_t ms) {
    struct page *p = page_of(self);
    int ticks = mp_obj_get_int(ms) * (int)TIMER_HZ / 1000, due = -1;
    p->busy = true;
    nlr_buf_t nlr;
    if (nlr_push(&nlr)) { p->busy = false; nlr_jump(nlr.ret_val); }
    int state = web_js_go(&p->w, ticks, &due);
    nlr_pop();
    p->busy = false;
    mp_obj_t t[2] = { MP_OBJ_NEW_SMALL_INT(state), mp_obj_new_int(due) };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_2(go_obj, page_go);
static mp_obj_t page_answer(mp_obj_t self, mp_obj_t answer) {
    web_js_answer(&page_of(self)->w, answer);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(answer_obj, page_answer);
/* changed(): whether a script has changed something since the last layout() */
static mp_obj_t page_changed(mp_obj_t self) {
    struct page *p = page_of(self);
    return mp_obj_new_bool(!p->styled || !p->laid);
}
static MP_DEFINE_CONST_FUN_OBJ_1(changed_obj, page_changed);

/* memory(): (nodes, items, styles, extra elements, and bytes for the page, its styles and its layout) */
static mp_obj_t page_memory(mp_obj_t self) {
    struct page *p = page_of(self);
    size_t used[3] = { 0 };
    for (int i = 0; i < 3; i++) for (const struct block *b = p->w.arenas[i].blocks; b; b = b->next) used[i] += b->size;
    mp_obj_t o[7] = { MP_OBJ_NEW_SMALL_INT(p->w.node_count), MP_OBJ_NEW_SMALL_INT(p->w.item_count), MP_OBJ_NEW_SMALL_INT(p->w.styles), MP_OBJ_NEW_SMALL_INT(p->w.extras),
                      MP_OBJ_NEW_SMALL_INT(used[0]), MP_OBJ_NEW_SMALL_INT(used[1]), MP_OBJ_NEW_SMALL_INT(used[2]) };
    return mp_obj_new_tuple(7, o);
}
static MP_DEFINE_CONST_FUN_OBJ_1(memory_obj, page_memory);

static const mp_rom_map_elem_t page_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&close_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&close_obj) },
    { MP_ROM_QSTR(MP_QSTR_worker), MP_ROM_PTR(&worker_obj) },
    { MP_ROM_QSTR(MP_QSTR_begin), MP_ROM_PTR(&begin_obj) },
    { MP_ROM_QSTR(MP_QSTR_begin_call), MP_ROM_PTR(&begin_call_obj) },
    { MP_ROM_QSTR(MP_QSTR_go), MP_ROM_PTR(&go_obj) },
    { MP_ROM_QSTR(MP_QSTR_answer), MP_ROM_PTR(&answer_obj) },
    { MP_ROM_QSTR(MP_QSTR_sheets), MP_ROM_PTR(&sheets_obj) },
    { MP_ROM_QSTR(MP_QSTR_sheet), MP_ROM_PTR(&sheet_obj) },
    { MP_ROM_QSTR(MP_QSTR_layout), MP_ROM_PTR(&layout_obj) },
    { MP_ROM_QSTR(MP_QSTR_shots), MP_ROM_PTR(&shots_obj) },
    { MP_ROM_QSTR(MP_QSTR_svg), MP_ROM_PTR(&svg_obj) },
    { MP_ROM_QSTR(MP_QSTR_picture_at), MP_ROM_PTR(&picture_at_obj) },
    { MP_ROM_QSTR(MP_QSTR_pictures), MP_ROM_PTR(&pictures_obj) },
    { MP_ROM_QSTR(MP_QSTR_unsized), MP_ROM_PTR(&unsized_obj) },
    { MP_ROM_QSTR(MP_QSTR_picture), MP_ROM_PTR(&picture_obj) },
    { MP_ROM_QSTR(MP_QSTR_drawing), MP_ROM_PTR(&drawing_obj) },
    { MP_ROM_QSTR(MP_QSTR_background), MP_ROM_PTR(&background_obj) },
    { MP_ROM_QSTR(MP_QSTR_fields), MP_ROM_PTR(&fields_obj) },
    { MP_ROM_QSTR(MP_QSTR_frames), MP_ROM_PTR(&frames_obj) },
    { MP_ROM_QSTR(MP_QSTR_hit), MP_ROM_PTR(&hit_obj) },
    { MP_ROM_QSTR(MP_QSTR_links), MP_ROM_PTR(&links_obj) },
    { MP_ROM_QSTR(MP_QSTR_find), MP_ROM_PTR(&find_obj) },
    { MP_ROM_QSTR(MP_QSTR_info), MP_ROM_PTR(&info_obj) },
    { MP_ROM_QSTR(MP_QSTR_tag), MP_ROM_PTR(&tag_obj) },
    { MP_ROM_QSTR(MP_QSTR_get), MP_ROM_PTR(&get_obj) },
    { MP_ROM_QSTR(MP_QSTR_text), MP_ROM_PTR(&text_obj) },
    { MP_ROM_QSTR(MP_QSTR_form), MP_ROM_PTR(&form_obj) },
    { MP_ROM_QSTR(MP_QSTR_inputs), MP_ROM_PTR(&inputs_obj) },
    { MP_ROM_QSTR(MP_QSTR_options), MP_ROM_PTR(&options_obj) },
    { MP_ROM_QSTR(MP_QSTR_on), MP_ROM_PTR(&on_obj) },
    { MP_ROM_QSTR(MP_QSTR_about), MP_ROM_PTR(&about_obj) },
    { MP_ROM_QSTR(MP_QSTR_memory), MP_ROM_PTR(&memory_obj) },
    { MP_ROM_QSTR(MP_QSTR_under), MP_ROM_PTR(&under_obj) },
    { MP_ROM_QSTR(MP_QSTR_scripts), MP_ROM_PTR(&scripts_obj) },
    { MP_ROM_QSTR(MP_QSTR_run), MP_ROM_PTR(&run_obj) },
    { MP_ROM_QSTR(MP_QSTR_call), MP_ROM_PTR(&call_obj) },
    { MP_ROM_QSTR(MP_QSTR_changed), MP_ROM_PTR(&changed_obj) },
};
static MP_DEFINE_CONST_DICT(page_locals, page_locals_table);
MP_DEFINE_CONST_OBJ_TYPE(web_type_page, MP_QSTR_Page, MP_TYPE_FLAG_NONE, make_new, page_make_new, locals_dict, &page_locals);

static const mp_rom_map_elem_t web_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__web) },
    { MP_ROM_QSTR(MP_QSTR_Fonts), MP_ROM_PTR(&web_type_fonts) },
    { MP_ROM_QSTR(MP_QSTR_Page), MP_ROM_PTR(&web_type_page) },
};
static MP_DEFINE_CONST_DICT(web_globals, web_globals_table);
const mp_obj_module_t web_module = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&web_globals };
MP_REGISTER_MODULE(MP_QSTR__web, web_module);
