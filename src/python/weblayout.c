/* Gives everything on a page its place, in pixels. Each box is laid out as if it began at
 * 0, 0 and then moved, with all that is in it, to where it belongs; so everything is laid
 * out once. How wide something wants to be is found out before, by measure(). */
#include <string.h>
#include "web.h"

struct range { int item, pending; };
struct pending { struct node *node; int x, y; };
struct result { int w, h, base, decor; struct range from; };   /* base: of its last line, from the top, or -1 */

static int max(int a, int b) { return a > b ? a : b; }
static int min(int a, int b) { return a < b ? a : b; }
static int clamp(float v) { return v != v ? 0 : v > FAR ? FAR : v < -FAR ? -FAR : (int)(v < 0 ? v - 0.5f : v + 0.5f); }
static bool space(char c) { return c == ' ' || c == '\n' || c == '\t' || c == '\r' || c == '\f'; }

/* ---- letters ---- */
static int font_of(const struct style *s) { return s->family * 4 + s->bold + 2 * s->italic; }
static int size_of(const struct style *s) { int n = s->size * 10 + 0.5f; return n < 10 ? 10 : n > 5000 ? 5000 : n; }
static int advance(struct web *w, int font, uint32_t c) {
    struct fonts *f = w->fonts;
    if (c >= 0x530) return font_advance(&f->f[font], font_find(&f->f[font], c));
    if (!f->advance[font][c]) f->advance[font][c] = font_advance(&f->f[font], font_find(&f->f[font], c)) + 1;
    return f->advance[font][c] - 1;
}
float web_text_width(struct web *w, const char *p, const char *end, int font, int size) {
    int units = 0;
    while (p < end) {
        uint32_t c = (uint8_t)*p < 128 ? (uint8_t)*p++ : web_utf8(&p, end);
        units += advance(w, font, c);
        if (units > 1 << 28) break;
    }
    return (float)units * size / (w->fonts->f[font].units * 10);
}
static float width_of(struct web *w, struct str s, const struct style *st) { return web_text_width(w, s.p, s.p + s.n, font_of(st), size_of(st)); }
static void metrics(struct web *w, const struct style *s, float *up, float *down, float *line) {
    const struct font *f = &w->fonts->f[font_of(s)];
    float k = s->size / f->units;
    *up = f->ascent * k;
    *down = f->descent * k;
    *line = s->line_px ? s->line : s->line > 0 ? s->line * s->size : *up + *down + f->gap * k;
}

/* ---- things that are seen ---- */
static struct item *add(struct web *w, int kind, struct node *node) {
    if (w->item_count >= MAX_ITEMS) { w->cut = true; w->item_count = MAX_ITEMS - 1; }
    w->items = web_grow(w, w->items, &w->item_room, w->item_count + 1, sizeof *w->items);
    struct item *i = &w->items[w->item_count++];
    *i = (struct item){ .kind = kind, .node = node };
    return i;
}
static void fill(struct web *w, int at, struct node *node, int x, int y, int width, int height, uint32_t color) {
    struct item *i = at < 0 ? add(w, I_FILL, node) : at < w->item_count ? &w->items[at] : NULL;
    if (i) *i = (struct item){ .kind = width > 0 && height > 0 ? I_FILL : I_GONE, .node = node, .x = x, .y = y, .w = width, .h = height, .color = color };
}
static struct range here(struct web *w) { return (struct range){ w->item_count, w->pending_count }; }
static void shift(struct web *w, struct range from, int x, int y) {
    if (!x && !y) return;
    for (int i = from.item; i < w->item_count; i++) { w->items[i].x += x; w->items[i].y += y; }
    for (int i = from.pending; i < w->pending_count; i++) { w->pending[i].x += x; w->pending[i].y += y; }
    w->work += (w->item_count - from.item) >> 4;
}

/* ---- sizes ---- */
static int px(struct len l, int full) { return l.kind == L_SET ? clamp(l.px + l.pct * full / 100) : 0; }
struct edges { int m[4], p[4], b[4]; };         /* p: padding and border together */
static struct edges edges_of(const struct style *s, int full) {
    struct edges e;
    for (int i = 0; i < 4; i++) {
        e.b[i] = s->border[i];
        e.m[i] = px(s->margin[i], full);
        e.p[i] = max(0, px(s->padding[i], full)) + e.b[i];
    }
    return e;
}
/* Nothing scrolls sideways: lists in lists and quotes in quotes stop moving to the right when hardly any room is left. */
static struct edges indented(const struct node *e, int full) {
    enum { LEAST = 60 };
    struct edges g = edges_of(e->style, full);
    if ((e->tag == T_ul || e->tag == T_ol || e->tag == T_dl || e->tag == T_dd || e->tag == T_blockquote) && full - g.m[LEFT] - g.m[RIGHT] - g.p[LEFT] - g.p[RIGHT] < LEAST)
        for (int i = LEFT; ; i = RIGHT) { g.m[i] = min(g.m[i], 0); g.p[i] = g.b[i]; if (i == RIGHT) break; }
    return g;
}
static struct node *kid(const struct node *e, const struct node *after) {      /* the next child, ::before and ::after too */
    if (!after) return e->extra[0] ? e->extra[0] : e->first ? e->first : e->extra[1];
    if (after == e->extra[1]) return NULL;
    if (after == e->extra[0]) return e->first ? e->first : e->extra[1];
    return after->next ? after->next : e->extra[1];
}
static bool is_blank(struct str s) { for (int i = 0; i < s.n; i++) if (!space(s.p[i])) return false; return true; }
static bool is_replaced(const struct node *e) {
    return e->tag == T_img || e->tag == T_svg || e->tag == T_textarea || e->tag == T_video || e->tag == T_iframe || e->tag == T_frame || e->tag == T_embed
        || (e->tag == T_input && !web_is(web_get(e, A_type), "submit") && !web_is(web_get(e, A_type), "button") && !web_is(web_get(e, A_type), "reset"));
}
static bool outside(const struct style *s) { return s->position >= P_ABSOLUTE; }
static bool loose_cells(const struct node *e) {             /* cells or rows without a table around them */
    if (e->style->display >= D_TABLE && e->style->display <= D_ROW) return false;
    for (struct node *c = kid(e, NULL); c; c = kid(e, c))
        if (c->tag && c->style && !outside(c->style) && !c->style->side && (c->style->display == D_ROW || c->style->display == D_ROW_GROUP || c->style->display == D_CELL)) return true;
    return false;
}

struct str web_picture_address(const struct node *e) {
    struct str src = web_trim(web_get(e, e->tag == T_video ? A_poster : A_src));
    static const int later[] = { A_data_src, A_data_original, A_data_lazy_src };
    if (e->tag == T_img && (!src.n || (src.n > 5 && !memcmp(src.p, "data:", 5))))
        for (int i = 0; i < 3; i++) { struct str s = web_trim(web_get(e, later[i])); if (s.n) return s; }
    if (e->tag == T_img && !src.n) {            /* only srcset: its first */
        struct str s = web_trim(web_get(e, web_attr(e, A_srcset) ? A_srcset : A_data_srcset));
        int n = 0;
        while (n < s.n && !space(s.p[n])) n++;
        while (n && s.p[n - 1] == ',') n--;
        return (struct str){ s.p, n };
    }
    return src;
}

/* The shape of an svg, from its viewBox. */
static bool view_box(struct str s, float *w, float *h) {
    const char *end = memchr(s.p, '>', s.n);
    if (!end) return false;
    for (const char *p = s.p; p + 8 < end; p++) {
        if (memcmp(p, "iewBox", 6) && memcmp(p, "iewbox", 6)) continue;
        float v[4] = { 0 };
        int n = 0;
        for (p += 6; p < end && n < 4;) {
            if (!((*p >= '0' && *p <= '9') || *p == '.')) { p++; continue; }
            float whole = 0, part = 1;
            while (p < end && *p >= '0' && *p <= '9') { if (whole < 1e6f) whole = whole * 10 + *p - '0'; p++; }
            if (p < end && *p == '.') for (p++; p < end && *p >= '0' && *p <= '9'; p++) whole += (*p - '0') * (part /= 10);
            v[n++] = whole;
        }
        *w = v[2];
        *h = v[3];
        return n == 4 && v[2] > 0 && v[3] > 0;
    }
    return false;
}

/* The size of the inside of a picture, field and the like. full: the room, or -1 while measuring; high: that of a % height, or -1. */
static void replaced_size(struct web *w, struct node *e, int full, int high, int *out_w, int *out_h, bool *words) {
    const struct style *s = e->style;
    int aw = web_int(web_get(e, A_width), 0), ah = web_int(web_get(e, A_height), 0);
    float ratio = s->ratio;
    int width = 0, height = 0;
    *words = false;
    if (e->tag == T_input || e->tag == T_textarea) {
        struct str type = web_get(e, A_type);
        if (e->tag == T_textarea) { width = max(10, min(web_int(web_get(e, A_cols), 30), 100)) * 8 + 12; height = max(2, min(web_int(web_get(e, A_rows), 3), 25)) * 16 + 10; }
        else if (web_is(type, "checkbox") || web_is(type, "radio")) width = height = 14;
        else if (web_is(type, "range") || web_is(type, "color") || web_is(type, "file") || web_is(type, "image")) { width = 80; height = 20; }
        else { width = max(4, min(web_int(web_get(e, A_size), 20), 70)) * 8 + 12; height = 24; }
        ratio = 0;
    } else {
        struct str a = web_get(e, A_width);     /* width="50%" */
        bool share = a.n && a.p[a.n - 1] == '%';
        if (e->tag == T_svg) {
            float vw, vh;
            if (view_box(e->text, &vw, &vh)) { if (!ratio) ratio = vw / vh; if (!aw && !ah) { width = 300 < vw ? 300 : clamp(vw); height = clamp(width / ratio); } }
            if (!aw && !ah && !width) { width = 24; height = 24; }
        }
        if (e->picture == 1 && e->pic_w > 0 && e->pic_h > 0) { width = e->pic_w; height = e->pic_h; if (!ratio) ratio = (float)width / height; }
        if (!ratio && aw > 0 && ah > 0) ratio = (float)aw / ah;
        if (aw > 0) { width = aw; if (!ah && ratio) height = clamp(aw / ratio); }
        if (ah > 0) { height = ah; if (!(aw > 0) && ratio) width = clamp(ah * ratio); }
        if (share && full >= 0) { struct str t = { a.p, a.n - 1 }; width = full * max(0, min(web_int(t, 100), 100)) / 100; height = ratio ? clamp(width / ratio) : height; }
        if (e->tag == T_video && !width) { width = 300; height = 150; }
        if (e->tag == T_iframe) {
            struct str b = web_get(e, A_height);
            if (!share) width = aw > 0 ? aw : 300;
            height = b.n && b.p[b.n - 1] == '%' ? (high >= 0 ? high * max(0, min(ah, 100)) / 100 : 150) : ah > 0 || web_is(b, "0") ? ah : 150;
            ratio = s->ratio;
        }
        if (e->tag == T_frame || e->tag == T_embed) { width = height = 0; *words = web_get(e, A_src).n > 0; }
    }
    struct edges g = edges_of(s, max(full, 0));
    int own_w = s->border_box ? g.p[LEFT] + g.p[RIGHT] : 0, own_h = s->border_box ? g.p[TOP] + g.p[BOTTOM] : 0;
    bool set_w = s->width.kind == L_SET && !(full < 0 && s->width.pct), set_h = s->height.kind == L_SET && (!s->height.pct || high >= 0);
    if (set_w) width = max(0, px(s->width, full) - own_w);
    if (set_h) height = max(0, px(s->height, high) - own_h);
    if (set_w && !set_h && ratio) height = clamp(width / ratio);
    if (set_h && !set_w && ratio) width = clamp(height * ratio);
    int before = width;
    if (s->max_w.kind == L_SET && !(full < 0 && s->max_w.pct)) width = min(width, max(0, px(s->max_w, full) - own_w));
    if (s->min_w.kind == L_SET && !(full < 0 && s->min_w.pct)) width = max(width, px(s->min_w, full) - own_w);
    if (e->tag == T_img && full > 0 && !set_w && width > full) width = full;            /* no page is wider than the window */
    if (width != before && ratio && !set_h) height = clamp(width / ratio);
    before = height;
    if (s->max_h.kind == L_SET && (!s->max_h.pct || high >= 0)) height = min(height, max(0, px(s->max_h, high) - own_h));
    if (s->min_h.kind == L_SET && (!s->min_h.pct || high >= 0)) height = max(height, px(s->min_h, high) - own_h);
    if (height != before && ratio && !set_w) width = clamp(height * ratio);
    if (e->tag == T_img && ((e->picture == 2 && !s->fit) || (e->picture != 1 && (!width || !height)))) {    /* its description instead */
        struct str alt = web_trim(web_get(e, A_alt));
        if (e->picture == 2) width = height = 0;
        *words = alt.n > 0 && (e->picture == 2 || !web_picture_address(e).n);
    }
    *out_w = min(width, FAR / 8);
    *out_h = min(height, FAR / 8);
}

static struct str label_of(const struct node *e) {          /* what a button without elements in it says */
    struct str v = web_trim(web_get(e, A_value));
    return v.n ? v : web_is(web_get(e, A_type), "reset") ? (struct str){ "Reset", 5 } : web_is(web_get(e, A_type), "submit") ? (struct str){ "Send", 4 } : v;
}
struct node *web_option(const struct node *e, int *count) {  /* the one that is chosen in a select */
    struct node *first = NULL, *chosen = NULL;
    struct node *c = e->first;
    while (c) {
        if (c->tag == T_option) { ++*count; if (!first) first = c; if (c->on) chosen = c; }
        if (c->first && c->tag != T_option) { c = c->first; continue; }
        while (c && !c->next) { c = c->parent; if (c == e) { c = NULL; break; } }
        if (c) c = c->next;
    }
    return chosen ? chosen : first;
}
static struct str first_text(const struct node *e) {
    for (const struct node *c = e ? e->first : NULL; c; c = c->next) if (!c->tag && !is_blank(c->text)) return web_trim(c->text);
    return (struct str){ "", 0 };
}

/* ---- how wide things want to be ---- */
struct room { float line, word; int least, most; bool gap; };
static void measure(struct web *w, struct node *e);
static int line_at(const struct style *s, struct line l, bool row, bool end, int count);
static void room_break(struct room *r) { r->least = max(r->least, clamp(r->word + 0.49f)); r->word = 0; }
static void room_line(struct room *r) { room_break(r); r->most = max(r->most, clamp(r->line + 0.49f)); r->line = 0; r->gap = false; }

static void room_text(struct web *w, struct room *r, struct str t, const struct style *s) {
    int font = font_of(s), size = size_of(s);
    bool pre = s->white == WS_PRE || s->white == WS_PRE_WRAP;
    if (s->size < 1) return;
    float gap = web_text_width(w, " ", &" "[1], font, size), wide = s->caps == CASE_UPPER ? 1.2f : 1;
    const char *p = t.p, *end = p + t.n;
    while (p < end) {
        if (space(*p)) {
            if (*p == '\n' && s->white >= WS_PRE) { room_line(r); p++; continue; }
            if (pre) { r->line += gap; r->word += gap; p++; continue; }
            r->gap = true;
            p++;
            continue;
        }
        const char *from = p;
        while (p < end && !space(*p)) p++;
        float x = web_text_width(w, from, p, font, size) * wide;
        if (r->gap) { if (r->line) r->line += gap; if (s->white == WS_NOWRAP) { if (r->word) r->word += gap; } else room_break(r); }
        r->gap = false;
        r->line += x;
        r->word += x;
    }
}
static void room_box(struct web *w, struct room *r, struct node *c, bool alone) {
    struct edges g = edges_of(c->style, 0);
    int around = g.m[LEFT] + g.m[RIGHT];
    measure(w, c);
    if (alone) {
        room_line(r);
        r->least = max(r->least, c->least + around);
        r->most = max(r->most, c->most + around);
        return;
    }
    if (r->gap) { r->line += 4; room_break(r); }
    r->gap = false;
    if (c->style->white != WS_NOWRAP) room_break(r);
    r->line += c->most + around;
    r->least = max(r->least, c->least + around);
}
static void room_children(struct web *w, struct room *r, struct node *e, const struct style *s) {
    web_stack();
    for (struct node *c = kid(e, NULL); c; c = kid(e, c)) {
        if (!c->tag) { room_text(w, r, c->text, s); continue; }
        if (!c->style || outside(c->style)) continue;
        if (c->tag == T_br) { room_line(r); continue; }
        const struct style *t = c->style;
        if (t->display == D_CONTENTS) room_children(w, r, c, t);
        else if (t->side) room_box(w, r, c, false);
        else if (t->display == D_INLINE && !is_replaced(c)) {
            struct edges g = edges_of(t, 0);
            r->line += g.m[LEFT] + g.p[LEFT];
            r->word += g.m[LEFT] + g.p[LEFT];
            room_children(w, r, c, t);
            r->line += g.m[RIGHT] + g.p[RIGHT];
            r->word += g.m[RIGHT] + g.p[RIGHT];
        } else room_box(w, r, c, t->display != D_INLINE && t->display != D_INLINE_BLOCK && t->display != D_INLINE_FLEX && t->display != D_INLINE_GRID && t->display != D_INLINE_TABLE);
    }
}

struct table;
static struct table *read_table(struct web *w, struct node *e);
static void table_room(struct web *w, struct table *t, int *least, int *most);

static void measure(struct web *w, struct node *e) {
    if (e->least >= 0) return;
    web_stack();
    web_tick(w);
    const struct style *s = e->style;
    struct edges g = edges_of(s, 0);
    int around = g.p[LEFT] + g.p[RIGHT], own = s->border_box ? 0 : around, least = 0, most = 0;
    if (is_replaced(e)) {
        int width, height;
        bool words;
        replaced_size(w, e, -1, -1, &width, &height, &words);
        if (words) width = min(200, clamp(width_of(w, web_get(e, A_alt), s)) + 2);
        least = most = width + around;
        if ((s->width.kind == L_SET && s->width.pct) || (s->max_w.kind == L_SET && s->max_w.pct)) least = around;
        e->least = least;
        e->most = most;
        return;
    }
    if (s->width.kind == L_SET && !s->width.pct) least = most = max(px(s->width, 0) + own, around);
    else {
        struct room r = { 0 };
        if (e->tag == T_select || e->tag == T_input) {
            int n = 0;
            struct str t = e->tag == T_input ? label_of(e) : first_text(web_option(e, &n));
            r.least = r.most = min(300, clamp(width_of(w, t, s)) + (e->tag == T_select ? 18 : 0) + 1);
        } else if (s->display == D_FLEX || s->display == D_INLINE_FLEX) {
            int n = 0, gap = px(s->gap_x, 0);
            for (struct node *c = kid(e, NULL); c; c = kid(e, c)) {
                struct room one = { 0 };
                if (!c->tag) { if (is_blank(c->text)) continue; room_text(w, &one, c->text, s); room_line(&one); }
                else if (!c->style || outside(c->style)) continue;
                else if (c->style->display == D_CONTENTS) { room_children(w, &one, c, c->style); room_line(&one); }
                else {
                    room_box(w, &one, c, true);
                    const struct style *t = c->style;
                    if (!s->column && t->basis.kind == L_SET && !t->basis.pct && t->basis.px > 0) {
                        struct edges h = edges_of(t, 0);
                        int b = px(t->basis, 0) + (t->border_box ? 0 : h.p[LEFT] + h.p[RIGHT]) + h.m[LEFT] + h.m[RIGHT];
                        one.most = t->grow > 0 ? max(b, one.most) : max(b, one.least);
                    }
                }
                if (s->column) { r.least = max(r.least, one.least); r.most = max(r.most, one.most); }
                else { r.most += one.most + (n ? gap : 0); r.least = s->wrap ? max(r.least, one.least) : r.least + one.least + (n ? gap : 0); }
                n++;
            }
        } else if ((s->display == D_GRID || s->display == D_INLINE_GRID) && s->columns && s->columns->fill < 0) {
            int gap = px(s->gap_x, 0), n = s->columns->count, a[60] = { 0 }, b[60] = { 0 }, at = 0;
            for (struct node *c = kid(e, NULL); c; c = kid(e, c)) {
                if (!c->tag || !c->style || outside(c->style)) continue;
                int i = line_at(s, c->style->place[1], false, false, n), end = line_at(s, c->style->place[3], false, true, n);
                if (i < 0) i = at++ % n;
                i = min(i, n - 1);
                struct room one = { 0 };
                room_box(w, &one, c, true);
                if (c->style->place[3].span > 1 || c->style->place[1].span > 1 || end > i + 1) continue;
                a[i] = max(a[i], one.least);
                b[i] = max(b[i], one.most);
            }
            for (int i = 0; i < n; i++) {
                const struct track *t = &s->columns->t[i];
                if (t->kind == TRACK_LEN && !t->len.pct) a[i] = b[i] = px(t->len, 0);
                r.least += a[i] + (i ? gap : 0);
                r.most += b[i] + (i ? gap : 0);
            }
        } else if (s->display == D_TABLE || s->display == D_INLINE_TABLE || loose_cells(e)) {
            struct table *t = read_table(w, e);
            table_room(w, t, &r.least, &r.most);
        } else {
            room_children(w, &r, e, s);
            room_line(&r);
        }
        least = r.least + around;
        most = max(r.most, r.least) + around;
    }
    if (s->max_w.kind == L_SET && !s->max_w.pct) { int m = px(s->max_w, 0) + own; least = min(least, m); most = min(most, m); }
    if (s->min_w.kind == L_SET && !s->min_w.pct) { int m = px(s->min_w, 0) + own; least = max(least, m); most = max(most, m); }
    if (s->clip && s->white != WS_PRE) least = min(least, around + 20);
    e->least = min(max(least, 0), FAR / 8);
    e->most = min(max(most, 0), FAR / 8);
}

/* ---- backgrounds and borders ---- */
enum { DECOR = 7 };     /* what is around it, its color, its picture, four sides */
static int reserve(struct web *w, const struct node *e, const struct style *s) {
    if (!(s->has_back || s->image.n || s->border[0] || s->border[1] || s->border[2] || s->border[3] || (e->tag == T_a && web_attr(e, A_href)))) return -1;
    int at = w->item_count;
    for (int i = 0; i < DECOR; i++) add(w, I_GONE, NULL);
    return at;
}
static void decorate(struct web *w, int at, struct node *e, const struct style *s, int x, int y, int width, int height) {
    if (w->scripting && width > 0 && height > 0) { fill(w, -1, e, x, y, width, height, 0); w->items[w->item_count - 1].kind = I_BOX; }       /* it moves with what is in it */
    if (at < 0 || at + DECOR > w->item_count) return;
    for (int i = 0; i < DECOR; i++) w->items[at + i].kind = I_GONE;
    if (s->invisible || width <= 0 || height <= 0) return;
    const uint16_t *b = s->border;
    const uint32_t *c = s->border_color;
    int round = min(s->radius, min(width, height) / 2);
    bool even = b[0] == b[1] && b[0] == b[2] && b[0] == b[3] && c[0] == c[1] && c[0] == c[2] && c[0] == c[3];
    if (round && even && b[0] && b[0] * 2 < width && b[0] * 2 < height) {       /* a round frame: an area in an area */
        fill(w, at, e, x, y, width, height, c[0]);
        fill(w, at + 1, e, x + b[0], y + b[0], width - 2 * b[0], height - 2 * b[0], s->has_back ? s->paint_color >> 24 < 255 ? s->back : s->paint_color : e->parent && e->parent->style ? e->parent->style->back : s->back);
        w->items[at].size = round;
        w->items[at + 1].size = max(0, round - b[0]);
    } else {
        if (e->tag == T_a) { fill(w, at, e, x, y, width, height, 0); w->items[at].kind = I_AREA; }
        if (s->has_back) { fill(w, at + 1, e, x, y, width, height, s->paint_color); if (even && !b[0]) w->items[at + 1].size = round; }
        if (b[TOP]) fill(w, at + 3, e, x, y, width, min(b[TOP], height), c[TOP]);
        if (b[BOTTOM]) fill(w, at + 4, e, x, y + height - min(b[BOTTOM], height), width, min(b[BOTTOM], height), c[BOTTOM]);
        if (b[LEFT]) fill(w, at + 5, e, x, y, min(b[LEFT], width), height, c[LEFT]);
        if (b[RIGHT]) fill(w, at + 6, e, x + width - min(b[RIGHT], width), y, min(b[RIGHT], width), height, c[RIGHT]);
    }
    if (s->image.n && s->image.n < 100000) {
        struct item *i = &w->items[at + 2];
        *i = (struct item){ .kind = I_PICTURE, .node = e, .x = x + b[LEFT], .y = y + b[TOP], .w = width - b[LEFT] - b[RIGHT], .h = height - b[TOP] - b[BOTTOM],
                            .text = s->image, .size = 1, .color = s->back };
        if (i->w <= 0 || i->h <= 0) i->kind = I_GONE;
    }
}
static void clip(struct web *w, int from, int x0, int y0, int x1, int y1, bool dots) {
    for (int i = from; i < w->item_count; i++) {
        struct item *t = &w->items[i];
        if (t->kind == I_GONE || t->kind == I_BOX) continue;
        if (t->kind == I_TEXT) {
            int middle = t->y - t->size / 35;
            if (middle < y0 || middle > y1 || t->x >= x1 || t->x + t->w <= x0) { t->kind = I_GONE; continue; }
            if (t->x + t->w <= x1 + 2) continue;
            const char *p = t->text.p, *end = p + t->text.n;
            float room = x1 - t->x, dot = dots ? web_text_width(w, "\xe2\x80\xa6", "\xe2\x80\xa6" + 3, t->font, t->size) : 0, used = 0;
            while (p < end) {
                const char *q = p;
                web_utf8(&q, end);
                float one = web_text_width(w, p, q, t->font, t->size);
                if (used + one > room - dot) break;
                used += one;
                p = q;
            }
            int n = p - t->text.p;
            if (dots) {
                char *copy = web_alloc(w, n + 4);
                memcpy(copy, t->text.p, n);
                memcpy(copy + n, "\xe2\x80\xa6", 3);
                t->text = (struct str){ copy, n + 3 };
            } else t->text.n = n;
            t->w = clamp(used + dot);
            if (!t->text.n) t->kind = I_GONE;
            continue;
        }
        int a = max(t->x, x0), b = max(t->y, y0), c = min(t->x + t->w, x1), d = min(t->y + t->h, y1);
        if (a >= c || b >= d) { t->kind = I_GONE; continue; }
        if (t->kind == I_FIELD) continue;
        if (t->full_w) { t->off_x += a - t->x; t->off_y += b - t->y; }
        else if (t->kind != I_FILL && t->kind != I_AREA && (c - a != t->w || d - b != t->h)) { t->full_w = t->w; t->full_h = t->h; t->off_x = a - t->x; t->off_y = b - t->y; }
        t->x = a; t->y = b; t->w = c - a; t->h = d - b;
    }
}

/* ---- text in lines, and blocks below each other ---- */
enum { W_TEXT, W_BOX, W_OPEN, W_CLOSE };
struct word { uint8_t kind; bool glued; float x, w; const struct style *style; struct node *node; struct str text; struct range from, to; int h, base; };
struct floating { int x0, x1, y0, y1, side; };
struct opened { int top; bool there; struct opened *outer; };
struct flow {
    struct web *w;
    int left, right, y, high;                   /* high: what a height in % means, or -1 */
    int gap_up, gap_down;                       /* margins that are still to come: the largest, the most negative */
    struct opened *opened;                      /* blocks whose top isn't known yet */
    struct floating *floats;
    int float_count, float_room;
    struct word *words;
    int count, word_room;
    float x;
    int start, limit;
    bool begun, space, cut;
    float space_w;
    const struct style *style, *inlines[MAX_DEPTH + 8];     /* the block; the elements with a color that go on from the line before */
    struct node *inline_nodes[MAX_DEPTH + 8];
    int inline_count;
    int align, base, lines;                     /* lines: how many more there may be, or -1 */
    struct node *marker;
    float indent;
};
static struct result layout(struct web *w, struct node *e, int full, int width, int height, int high);
static void children(struct flow *f, struct node *e, const struct style *s);

static void commit(struct flow *f) {            /* the margins */
    f->y = min(f->y + f->gap_up + f->gap_down, FAR);
    f->gap_up = f->gap_down = 0;
    for (struct opened *o = f->opened; o && !o->there; o = o->outer) { o->there = true; o->top = f->y; }
}
static void margin(struct flow *f, int m) {
    if (m > 0) f->gap_up = max(f->gap_up, m);
    else f->gap_down = min(f->gap_down, m);
}
static void bounds(struct flow *f, int y, int *left, int *right) {
    *left = f->left;
    *right = f->right;
    for (int i = f->float_count - 1; i >= 0; i--) {
        struct floating *o = &f->floats[i];
        if (y < o->y0 || y >= o->y1) continue;
        if (o->side == 1) *left = max(*left, o->x1); else *right = min(*right, o->x0);
    }
    f->w->work += f->float_count >> 3;
}
static int next_end(struct flow *f, int y) {    /* where the next float ends, or y if there is none */
    int out = FAR;
    for (int i = 0; i < f->float_count; i++) if (f->floats[i].y0 <= y && y < f->floats[i].y1) out = min(out, f->floats[i].y1);
    return out == FAR ? y : out;
}
static void begin_line(struct flow *f) {
    if (f->begun) return;
    commit(f);
    bounds(f, f->y, &f->start, &f->limit);
    while (f->limit - f->start < min(60, f->right - f->left)) {
        int y = next_end(f, f->y);
        if (y == f->y) break;
        f->y = y;
        bounds(f, f->y, &f->start, &f->limit);
    }
    f->begun = true;
    f->x = f->start + f->indent;
    f->indent = 0;
    f->space = false;
}
static struct word *new_word(struct flow *f, int kind, const struct style *s, struct node *node) {
    f->words = web_grow(f->w, f->words, &f->word_room, f->count + 1, sizeof *f->words);
    struct word *o = &f->words[f->count++];
    *o = (struct word){ .kind = kind, .style = s, .node = node, .x = f->x };
    return o;
}

static int roman(int n, char *to) {
    static const struct { int v; const char *s; } r[] = { { 1000, "m" }, { 900, "cm" }, { 500, "d" }, { 400, "cd" }, { 100, "c" }, { 90, "xc" }, { 50, "l" }, { 40, "xl" }, { 10, "x" }, { 9, "ix" }, { 5, "v" }, { 4, "iv" }, { 1, "i" } };
    char *p = to;
    for (int i = 0; i < 13; i++) for (; n >= r[i].v && p - to < 20; n -= r[i].v) { strcpy(p, r[i].s); p += strlen(p); }
    return p - to;
}
static void put_marker(struct flow *f, int base) {
    struct node *e = f->marker, *list = e->parent;
    struct web *w = f->w;
    const struct style *s = e->style;
    f->marker = NULL;
    int n = web_int(web_get(e, A_value), 0);
    if (!n && list) n = web_int(web_get(list, A_start), 1) + e->index;
    if (s->list == LIST_NONE || s->invisible) return;
    char buf[32];
    int size = 0;
    if (s->list < LIST_NONE) size = web_put_utf8(buf, s->list == LIST_DISC ? 0x2022 : s->list == LIST_CIRCLE ? 0x25E6 : 0x25AA) - buf;
    else {
        if ((s->list == LIST_ALPHA || s->list == LIST_UPPER_ALPHA) && n > 0 && n <= 26) buf[size++] = 'a' + n - 1;
        else if (s->list >= LIST_ROMAN && n > 0 && n < 4000) size = roman(n, buf);
        else {
            char digits[12];
            int k = 0, m = n < 0 ? -n : n;
            do digits[k++] = '0' + m % 10; while (m /= 10);
            if (n < 0) buf[size++] = '-';
            while (k) buf[size++] = digits[--k];
        }
        if (s->list == LIST_UPPER_ALPHA || s->list == LIST_UPPER_ROMAN) for (int i = 0; i < size; i++) if (buf[i] >= 'a') buf[i] -= 32;
        buf[size++] = '.';
    }
    char *text = web_alloc(w, size);
    memcpy(text, buf, size);
    struct item *i = add(w, I_TEXT, e);
    i->text = (struct str){ text, size };
    i->font = font_of(s);
    i->size = size_of(s);
    i->w = clamp(width_of(w, i->text, s));
    i->x = f->left - i->w - 7;
    i->y = base;
    i->color = s->color;
}

static void inline_back(struct flow *f, const struct style *s, struct node *e, float x0, float x1, int base, bool first, bool last) {
    if (s->invisible || x1 <= x0) return;
    float up, down, line;
    metrics(f->w, s, &up, &down, &line);
    struct edges g = edges_of(s, f->right - f->left);
    int top = base - clamp(up) - g.p[TOP], bottom = base + clamp(down) + g.p[BOTTOM], a = clamp(x0), b = clamp(x1);
    if (s->has_back) fill(f->w, -1, e, a, top, b - a, bottom - top, s->paint_color);
    if (s->border[TOP]) fill(f->w, -1, e, a, top, b - a, s->border[TOP], s->border_color[TOP]);
    if (s->border[BOTTOM]) fill(f->w, -1, e, a, bottom - s->border[BOTTOM], b - a, s->border[BOTTOM], s->border_color[BOTTOM]);
    if (s->border[LEFT] && first) fill(f->w, -1, e, a, top, s->border[LEFT], bottom - top, s->border_color[LEFT]);
    if (s->border[RIGHT] && last) fill(f->w, -1, e, b - s->border[RIGHT], top, s->border[RIGHT], bottom - top, s->border_color[RIGHT]);
}

static void end_line(struct flow *f) {
    struct web *w = f->w;
    if (!f->begun) return;
    f->begun = f->space = false;
    if (!f->count) return;
    web_tick(w);
    if (!f->lines) {                            /* line-clamp: no more of them */
        for (int i = 0; i < f->count; i++) {    /* boxes are laid out already */
            struct word *o = &f->words[i];
            if (o->kind == W_BOX) for (int k = o->from.item; k < o->to.item; k++) w->items[k].kind = I_GONE;
            else if (o->kind == W_OPEN && f->inline_count < MAX_DEPTH + 8) { f->inlines[f->inline_count] = o->style; f->inline_nodes[f->inline_count++] = o->node; }
            else if (o->kind == W_CLOSE && f->inline_count) f->inline_count--;
        }
        f->count = 0;
        f->cut = true;
        return;
    }
    if (f->lines > 0) f->lines--;
    float up, down, line, a, d;
    metrics(w, f->style, &up, &down, &line);
    a = up + (line - up - down) / 2;
    d = line - a;
    bool any = false;
    int tall = 0;
    for (int i = 0; i < f->count; i++) {
        struct word *o = &f->words[i];
        if (o->kind == W_TEXT) {
            metrics(w, o->style, &up, &down, &line);
            float above = up + (line - up - down) / 2, lift = o->style->valign == VA_SUPER ? o->style->size * 0.4f : o->style->valign == VA_SUB ? -o->style->size * 0.2f : 0;
            if (above + lift > a) a = above + lift;
            if (line - above - lift > d) d = line - above - lift;
            any = true;
        } else if (o->kind == W_BOX) {
            int v = o->style->valign;
            if (v == VA_TOP || v == VA_BOTTOM) tall = max(tall, o->h);
            else {
                float above = v == VA_MIDDLE ? o->h / 2.0f + f->style->size * 0.25f : o->base;
                if (above > a) a = above;
                if (o->h - above > d) d = o->h - above;
            }
            any = true;
        }
    }
    if (tall > a + d) d = tall - a;
    int top = f->y, base = top + clamp(a), height = clamp(a + d);
    float end = f->x;
    int move = f->align == AL_CENTER ? max(0, clamp((f->limit - end) / 2)) : f->align == AL_END ? max(0, clamp(f->limit - end)) : 0;
    if (f->marker && any) put_marker(f, base);
    /* what is behind the words: elements in the line that have a color */
    float from[MAX_DEPTH + 8];
    bool first[MAX_DEPTH + 8];
    int back = f->inline_count;
    for (int i = 0; i < back; i++) { from[i] = f->start; first[i] = false; }
    for (int i = 0; i < f->count; i++) {
        struct word *o = &f->words[i];
        if (o->kind == W_OPEN && back < MAX_DEPTH + 8) { f->inlines[back] = o->style; f->inline_nodes[back] = o->node; from[back] = o->x; first[back++] = true; }
        else if (o->kind == W_CLOSE && back) { back--; inline_back(f, f->inlines[back], f->inline_nodes[back], from[back] + move, o->x + move, base, first[back], true); }
    }
    for (int i = 0; i < back; i++) inline_back(f, f->inlines[i], f->inline_nodes[i], from[i] + move, end + move, base, first[i], false);
    f->inline_count = back;
    for (int i = 0; i < f->count; i++) {
        struct word *o = &f->words[i];
        const struct style *s = o->style;
        if (o->kind == W_BOX) {
            int y = s->valign == VA_TOP ? top : s->valign == VA_BOTTOM ? top + height - o->h : s->valign == VA_MIDDLE ? base - clamp(o->h / 2.0f + f->style->size * 0.25f) : base - o->base;
            int x = clamp(o->x + move);
            for (int k = o->from.item; k < o->to.item; k++) { w->items[k].x += x; w->items[k].y += y; }
            for (int k = o->from.pending; k < o->to.pending; k++) { w->pending[k].x += x; w->pending[k].y += y; }
        } else if (o->kind == W_TEXT && !s->invisible) {
            int y = base - (s->valign == VA_SUPER ? clamp(s->size * 0.4f) : s->valign == VA_SUB ? -clamp(s->size * 0.2f) : 0), x = clamp(o->x + move), wide = clamp(o->x + o->w + move) - x;
            struct item *t = add(w, I_TEXT, o->node);
            t->text = o->text;
            t->font = font_of(s);
            t->size = size_of(s);
            t->x = x; t->y = y; t->w = wide;
            t->color = s->color;
            int until = i + 1 < f->count && f->words[i + 1].kind == W_TEXT && f->words[i + 1].node == o->node ? clamp(f->words[i + 1].x + move) - x : wide;
            if (s->underline) fill(w, -1, o->node, x, y + max(1, clamp(s->size * 0.1f)), until, max(1, clamp(s->size / 16)), s->color);
            if (s->strike) fill(w, -1, o->node, x, y - clamp(s->size * 0.28f), until, max(1, clamp(s->size / 16)), s->color);
        }
    }
    f->count = 0;
    if (any) { f->base = base; f->y += height; }
}

static void break_line(struct flow *f) {        /* what is stuck to the last word goes with it */
    int at = f->count;
    while (at && f->words[at - 1].glued) at--;
    if (at) at--;                               /* the one before which there was a space */
    while (at && f->words[at - 1].kind == W_OPEN) at--;
    bool whole = true;
    for (int i = 0; i < at; i++) if (f->words[i].kind <= W_BOX) whole = false;
    if (whole || f->count - at > 40 || f->space) { end_line(f); return; }
    struct word kept[40];
    int n = f->count - at;
    memcpy(kept, f->words + at, n * sizeof *kept);
    f->count = at;
    float from = kept[0].x, end = f->x;
    f->x = from;
    end_line(f);
    begin_line(f);
    for (int i = 0; i < n; i++) {
        struct word *o = new_word(f, W_TEXT, NULL, NULL);
        float x = kept[i].x - from + f->start;
        *o = kept[i];
        o->x = x;
    }
    f->x = f->start + end - from;
}

static void word(struct flow *f, struct str t, const struct style *s, struct node *node, float width) {
    bool wraps = s->white != WS_NOWRAP && s->white != WS_PRE;
    begin_line(f);
    float gap = f->space && f->count ? f->space_w : 0;
    if (wraps && f->count && f->x + gap + width > f->limit + 0.5f) {
        if (gap) end_line(f); else break_line(f);
        begin_line(f);
        gap = 0;
    }
    if (!f->count) {
        while (f->x + width > f->limit && f->float_count) {         /* below the float, if there is more room */
            int y = next_end(f, f->y);
            if (y == f->y) break;
            f->y = y;
            f->begun = false;
            begin_line(f);
        }
    }
    if (wraps && f->x + width > f->limit + 0.5f && !gap) {           /* longer than a whole line */
        const char *p = t.p, *end = p + t.n, *from = p;
        int font = font_of(s), size = size_of(s);
        float used = 0;
        while (p < end) {
            const char *q = p;
            web_utf8(&q, end);
            float one = web_text_width(f->w, p, q, font, size);
            if (f->x + used + one > f->limit && p > from) {
                struct word *o = new_word(f, W_TEXT, s, node);
                o->text = (struct str){ from, p - from };
                o->w = used;
                f->x += used;
                end_line(f);
                begin_line(f);
                from = p;
                used = 0;
            }
            used += one;
            p = q;
        }
        t = (struct str){ from, end - from };
        width = used;
    }
    struct word *last = f->count ? &f->words[f->count - 1] : NULL;
    if (gap && last && last->kind == W_TEXT && last->style == s && last->node == node && last->text.p + last->text.n + 1 == t.p && *(t.p - 1) == ' ') {
        last->text.n += 1 + t.n;
        last->w += gap + width;
        last->glued = false;
        f->x += gap + width;
        f->space = false;
        return;
    }
    bool glued = last && !gap;
    f->x += gap;
    struct word *o = new_word(f, W_TEXT, s, node);
    o->text = t;
    o->w = width;
    o->glued = glued;
    f->x += width;
    f->space = false;
}

static struct str change_case(struct web *w, struct str t, int how) {
    char *out = web_alloc(w, t.n * 2 + 4), *to = out;
    const char *p = t.p, *end = p + t.n;
    bool begins = true;
    while (p < end && to - out < t.n * 2 - 4 + 4) {
        const char *from = p;
        uint32_t c = web_utf8(&p, end);
        bool up = how == CASE_UPPER || (how == CASE_FIRST && begins), down = how == CASE_LOWER;
        begins = c == ' ' || c == '\n' || c == '-';
        if (up) {
            if (c >= 'a' && c <= 'z') c -= 32;
            else if (c == 0xDF || c == 0xF7 || c == 0x387) { }
            else if (c == 0xFF) c = 0x178;
            else if (c >= 0xE0 && c <= 0xFE) c -= 32;
            else if (c == 0x3C2) c = 0x3A3;
            else if (how == CASE_UPPER && c == 0x3AC) c = 0x391;          /* Greek capitals have no accents */
            else if (how == CASE_UPPER && c >= 0x3AD && c <= 0x3AF) c = (const uint16_t[]){ 0x395, 0x397, 0x399 }[c - 0x3AD];
            else if (how == CASE_UPPER && c >= 0x3CC && c <= 0x3CE) c = (const uint16_t[]){ 0x39F, 0x3A5, 0x3A9 }[c - 0x3CC];
            else if (c == 0x3AC) c = 0x386;
            else if (c >= 0x3AD && c <= 0x3AF) c -= 37;
            else if (c == 0x3CC) c = 0x38C;
            else if (c == 0x3CD || c == 0x3CE) c -= 63;
            else if (c >= 0x3B1 && c <= 0x3CB) c -= 32;
            else if (c >= 0x430 && c <= 0x44F) c -= 32;
            else if (c >= 0x450 && c <= 0x45F) c -= 80;
            else if (c >= 0x100 && c <= 0x17F && c != 0x131 && c != 0x138 && c != 0x149 && c != 0x17F) {
                bool odd = (c >= 0x139 && c <= 0x148) || (c >= 0x179 && c <= 0x17E);
                if (odd ? !(c & 1) : (c & 1)) c--;
            }
        } else if (down) {
            if (c >= 'A' && c <= 'Z') c += 32;
            else if ((c >= 0xC0 && c <= 0xDE && c != 0xD7) || (c >= 0x391 && c <= 0x3AB) || (c >= 0x410 && c <= 0x42F)) c += 32;
            else if (c >= 0x400 && c <= 0x40F) c += 80;
        } else if (how != CASE_FIRST) { memcpy(to, from, p - from); to += p - from; continue; }
        to = web_put_utf8(to, c);
    }
    return (struct str){ out, to - out };
}

static void text(struct flow *f, struct str t, const struct style *s, struct node *node) {
    if (s->size < 1 || !t.n) return;
    if (s->caps && !is_blank(t)) t = change_case(f->w, t, s->caps);
    int font = font_of(s), size = size_of(s);
    float gap = web_text_width(f->w, " ", &" "[1], font, size);
    const char *p = t.p, *end = p + t.n;
    bool pre = s->white == WS_PRE || s->white == WS_PRE_WRAP;
    while (p < end) {
        if (space(*p)) {
            if (*p == '\n' && s->white >= WS_PRE) {
                if (f->begun && f->count) end_line(f);
                else {
                    begin_line(f);
                    float up, down, line;
                    metrics(f->w, s, &up, &down, &line);
                    f->begun = false;
                    f->y += clamp(line);
                }
                p++;
                continue;
            }
            if (pre) {                          /* spaces that are seen */
                const char *from = p;
                int n = 0;
                begin_line(f);
                while (p < end && space(*p) && *p != '\n') { n += *p == '\t' ? 8 : 1; p++; }
                (void)from;
                if (!f->count) new_word(f, W_TEXT, s, node)->text = (struct str){ "", 0 };
                f->x += n * gap;
                f->space = false;
                continue;
            }
            f->space = true;
            f->space_w = gap;
            p++;
            continue;
        }
        const char *from = p;
        while (p < end && !space(*p)) {
            uint8_t c = *p;
            if (c >= 0xE3 && c <= 0xED) {       /* Chinese and the like: a line can end anywhere */
                if (p > from) break;
                web_utf8(&p, end);
                break;
            }
            p++;
        }
        word(f, (struct str){ from, p - from }, s, node, web_text_width(f->w, from, p, font, size));
        web_tick(f->w);
    }
}

static void put_box(struct flow *f, struct node *e, struct result r, int full) {
    const struct style *s = e->style;
    struct edges g = edges_of(s, full);
    int wide = r.w + g.m[LEFT] + g.m[RIGHT];
    struct range to = here(f->w);
    begin_line(f);
    float gap = f->space && f->count ? f->space_w : 0;
    if (f->count && s->white != WS_PRE && f->style->white != WS_NOWRAP && f->x + gap + wide > f->limit + 0.5f) { end_line(f); begin_line(f); gap = 0; }
    while (!f->count && f->x + wide > f->limit && f->float_count) {
        int y = next_end(f, f->y);
        if (y == f->y) break;
        f->y = y;
        f->begun = false;
        begin_line(f);
    }
    f->x += gap;
    struct word *o = new_word(f, W_BOX, s, e);
    o->from = r.from;
    o->to = to;
    o->w = wide;
    o->h = r.h + g.m[TOP] + g.m[BOTTOM];
    o->base = r.base >= 0 && !(s->clip && !is_replaced(e)) ? r.base + g.m[TOP] : o->h;
    /* it goes to the place that end_line finds for all of it */
    for (int k = r.from.item; k < to.item; k++) { f->w->items[k].x += g.m[LEFT]; f->w->items[k].y += g.m[TOP]; }
    for (int k = r.from.pending; k < to.pending; k++) { f->w->pending[k].x += g.m[LEFT]; f->w->pending[k].y += g.m[TOP]; }
    f->x += wide;
    f->space = false;
}

static int fit_width(struct web *w, struct node *e, int room) {          /* of something that is as wide as it needs to be */
    measure(w, e);
    return max(min(e->most, max(room, 0)), e->least);
}
/* Its width with padding and border, or -1 if it isn't said. */
static int said_width(struct web *w, struct node *e, int full, const struct edges *g) {
    const struct style *s = e->style;
    int own = s->border_box ? 0 : g->p[LEFT] + g->p[RIGHT];
    if (s->width.kind == L_SET) return max(px(s->width, full) + own, g->p[LEFT] + g->p[RIGHT]);
    if (s->width.kind == L_AUTO) return -1;
    measure(w, e);
    return s->width.kind == L_MIN ? e->least : s->width.kind == L_MAX ? e->most : max(min(e->most, full), e->least);
}
static int limited(const struct style *s, int width, int full, const struct edges *g) {
    int own = s->border_box ? 0 : g->p[LEFT] + g->p[RIGHT];
    if (s->max_w.kind == L_SET) width = min(width, px(s->max_w, full) + own);
    if (s->min_w.kind == L_SET) width = max(width, px(s->min_w, full) + own);
    return max(width, 0);
}

static void clear_floats(struct flow *f, int side) {
    int y = f->y + f->gap_up + f->gap_down, to = y;
    for (int i = 0; i < f->float_count; i++) if (f->floats[i].side & side) to = max(to, f->floats[i].y1);
    if (to > y) { commit(f); f->y = to; }
}

static void put_float(struct flow *f, struct node *e) {
    struct web *w = f->w;
    const struct style *s = e->style;
    int full = f->right - f->left;
    struct edges g = edges_of(s, full);
    int around = g.m[LEFT] + g.m[RIGHT], width = said_width(w, e, full, &g);
    if (width < 0 && !is_replaced(e)) width = fit_width(w, e, full - around);
    if (width >= 0) width = limited(s, width, full, &g);
    struct result r = layout(w, e, full, is_replaced(e) ? -1 : width, -1, f->high);
    int wide = r.w + around, high = r.h + g.m[TOP] + g.m[BOTTOM], left, right;
    int y = f->y + (f->begun ? 0 : f->gap_up + f->gap_down);
    if (s->clear) for (int i = 0; i < f->float_count; i++) if (f->floats[i].side & s->clear) y = max(y, f->floats[i].y1);
    for (int i = 0; i < f->float_count; i++) y = max(y, f->floats[i].y0);
    if (f->begun && f->count && f->x + wide > f->limit) {
        float up, down, line;
        metrics(w, f->style, &up, &down, &line);
        y = max(y, f->y + clamp(line));         /* below this line */
    }
    for (;;) {
        bounds(f, y, &left, &right);
        int next = next_end(f, y);
        if (right - left >= wide || next == y) break;
        y = next;
    }
    int x = s->side == 1 ? left : max(left, right - wide);
    shift(w, r.from, x + g.m[LEFT], y + g.m[TOP]);
    if (high > 0 && wide > 0) {
        f->floats = web_grow(w, f->floats, &f->float_room, f->float_count + 1, sizeof *f->floats);
        f->floats[f->float_count++] = (struct floating){ x, x + wide, y, y + high, s->side };
    }
    if (f->begun && y <= f->y && high > 0) {    /* beside the words that are there already */
        if (s->side == 2) f->limit = min(f->limit, x);
        else {
            int by = x + wide - f->start;
            if (by > 0) { f->start += by; f->x += by; for (int i = 0; i < f->count; i++) f->words[i].x += by; }
        }
    }
}

static void put_pending(struct web *w, struct node *e, int x, int y) {
    w->pending = web_grow(w, w->pending, &w->pending_room, w->pending_count + 1, sizeof *w->pending);
    w->pending[w->pending_count++] = (struct pending){ e, x, y };
}

/* Elements with a position of their own, in the box x, y, width, height. */
static void place_pending(struct web *w, struct range from, int x, int y, int width, int height, bool all) {
    int count = w->pending_count - from.pending;
    if (count <= 0) return;
    struct pending *list = web_alloc(w, count * sizeof *list);
    memcpy(list, w->pending + from.pending, count * sizeof *list);
    w->pending_count = from.pending;
    for (int i = 0; i < count; i++) {
        struct node *e = list[i].node;
        const struct style *s = e->style;
        if (s->position == P_FIXED && !all) { put_pending(w, e, list[i].x, list[i].y); continue; }
        bool has[4];
        int at[4];
        for (int k = 0; k < 4; k++) { has[k] = s->inset[k].kind == L_SET; at[k] = px(s->inset[k], k == LEFT || k == RIGHT ? width : height); }
        if (s->position == P_FIXED && (has[BOTTOM] && !(has[TOP] && s->height.kind == L_SET))) continue;    /* a bar over the page, or something that hides it */
        struct edges g = edges_of(s, width);
        int room = width - (has[LEFT] ? at[LEFT] : 0) - (has[RIGHT] ? at[RIGHT] : 0) - g.m[LEFT] - g.m[RIGHT];
        int wide = said_width(w, e, width, &g), high = -1;
        if (!is_replaced(e)) {
            if (wide < 0) wide = has[LEFT] && has[RIGHT] ? max(room, 0) : fit_width(w, e, has[LEFT] || has[RIGHT] ? room : max(room, 0));
            wide = limited(s, wide, width, &g);
        } else wide = -1;
        if (has[TOP] && has[BOTTOM] && s->height.kind == L_AUTO && !is_replaced(e)) high = max(0, height - at[TOP] - at[BOTTOM] - g.m[TOP] - g.m[BOTTOM]);
        struct result r = layout(w, e, width, wide, high, height);
        int px_ = has[LEFT] ? x + at[LEFT] + g.m[LEFT] : has[RIGHT] ? x + width - at[RIGHT] - r.w - g.m[RIGHT] : list[i].x + g.m[LEFT];
        if (has[LEFT] && has[RIGHT] && s->margin[LEFT].kind == L_AUTO && s->margin[RIGHT].kind == L_AUTO) px_ = x + at[LEFT] + max(0, width - at[LEFT] - at[RIGHT] - r.w) / 2;
        int py_ = has[TOP] ? y + at[TOP] + g.m[TOP] : has[BOTTOM] ? y + height - at[BOTTOM] - r.h - g.m[BOTTOM] : list[i].y + g.m[TOP];
        shift(w, r.from, px_, py_);
        if (s->under && r.from.item > from.item) {              /* behind what is there */
            int n = w->item_count - r.from.item, before = r.from.item - from.item;
            int first = from.item;
            for (int k = 0; k < DECOR && first < r.from.item && w->items[first].node == e->parent; k++, before--) first++;
            struct item *copy = web_alloc(w, n * sizeof *copy);
            memcpy(copy, w->items + r.from.item, n * sizeof *copy);
            memmove(w->items + first + n, w->items + first, before * sizeof *copy);
            memcpy(w->items + first, copy, n * sizeof *copy);
        }
    }
}

static bool own_flow(const struct node *e) {    /* what is in it has nothing to do with floats outside */
    const struct style *s = e->style;
    return s->display >= D_FLEX || s->clip == 1 || (s->clip && s->white < WS_PRE) || is_replaced(e) || e->tag == T_button || e->tag == T_select || e->tag == T_input || loose_cells(e);
}

static void block(struct flow *f, struct node *e) {
    struct web *w = f->w;
    const struct style *s = e->style;
    web_stack();
    end_line(f);
    int full = f->right - f->left;
    struct edges g = indented(e, full);
    int around = g.p[LEFT] + g.p[RIGHT];
    if (s->clear) clear_floats(f, s->clear);
    int width = said_width(w, e, full, &g);
    bool flows = !own_flow(e) || s->display == D_ITEM, simple = flows && !(s->clip == 1 || loose_cells(e));
    if (s->display == D_ITEM && s->list != LIST_NONE) f->marker = e;
    else if (s->display == D_ITEM && f->marker) f->marker = NULL;
    if (!simple) {
        int left = f->left, right = f->right, x;
        margin(f, g.m[TOP]);
        if (f->float_count) {                   /* beside the floats, if there is room */
            measure(w, e);
            int need = width >= 0 ? width : e->least, y = f->y + f->gap_up + f->gap_down;
            for (;;) {
                bounds(f, y, &left, &right);
                int next = next_end(f, y);
                if (right - left >= need + max(0, g.m[LEFT]) + max(0, g.m[RIGHT]) || next == y) break;
                y = next;
            }
            if (y > f->y + f->gap_up + f->gap_down) { commit(f); f->y = y; }
        }
        int room = right - left - g.m[LEFT] - g.m[RIGHT];
        if (width < 0) width = s->display == D_TABLE || loose_cells(e) || e->tag == T_button || e->tag == T_select || e->tag == T_input ? fit_width(w, e, room) : max(room, 0);
        width = limited(s, width, full, &g);
        if (s->display == D_TABLE && width > room && e->least <= room) width = max(room, 0);
        struct result r = layout(w, e, full, is_replaced(e) ? -1 : width, -1, f->high);
        int spare = right - left - r.w - g.m[LEFT] - g.m[RIGHT];
        bool auto_l = s->margin[LEFT].kind == L_AUTO, auto_r = s->margin[RIGHT].kind == L_AUTO;
        x = left + g.m[LEFT] + (spare > 0 ? auto_l && auto_r ? spare / 2 : auto_l ? spare : !auto_r && f->style->align == AL_CENTER && e->parent && e->parent->tag == T_center ? spare / 2 : 0 : 0);
        if (r.h > 0 || w->item_count > r.from.item) {
            commit(f);
            if (f->marker) { put_marker(f, f->y + (r.base > 0 ? r.base : 14)); }
        }
        shift(w, r.from, x, f->y);
        if (r.base >= 0) f->base = f->y + r.base;
        f->y = min(f->y + r.h, FAR);
        margin(f, g.m[BOTTOM]);
        return;
    }
    int spare = 0;
    if (width < 0) width = max(full - g.m[LEFT] - g.m[RIGHT], 0);
    int before = width;
    width = limited(s, width, full, &g);
    if (width != before || s->width.kind != L_AUTO) spare = full - width - g.m[LEFT] - g.m[RIGHT];
    int x = f->left + g.m[LEFT];
    if (spare > 0) {
        if (s->margin[LEFT].kind == L_AUTO) x += s->margin[RIGHT].kind == L_AUTO ? spare / 2 : spare;
        else if (e->parent && e->parent->tag == T_center) x += spare / 2;
    }
    struct flow old = *f;                       /* what of it changes inside; the rest is put back below */
    struct range from = here(w);
    int decor = reserve(w, e, s);
    struct opened mine = { .outer = f->opened };
    margin(f, g.m[TOP]);
    f->opened = &mine;
    if (g.p[TOP]) { commit(f); f->y += g.p[TOP]; }
    f->left = x + g.p[LEFT];
    f->right = max(x + width - g.p[RIGHT], f->left);
    f->style = s;
    f->align = s->align;
    f->indent = s->indent;
    if (s->lines) f->lines = s->lines;
    int own_h = s->border_box ? 0 : g.p[TOP] + g.p[BOTTOM], height = -1;
    if (s->height.kind == L_SET && (!s->height.pct || f->high >= 0)) height = px(s->height, f->high) + own_h;
    f->high = height >= 0 ? max(0, height - g.p[TOP] - g.p[BOTTOM]) : -1;
    children(f, e, s);
    end_line(f);
    f->indent = 0;
    int least = height;
    if (s->min_h.kind == L_SET && (!s->min_h.pct || old.high >= 0)) least = max(least, px(s->min_h, old.high) + own_h);
    if (g.p[BOTTOM] || least > 0) commit(f);
    f->opened = mine.outer;
    if (!mine.there && (g.p[BOTTOM] || g.p[TOP] || least > 0)) mine.top = f->y;
    if (mine.there || g.p[BOTTOM] || least > 0) {
        f->y += g.p[BOTTOM];
        if (s->ratio > 0 && height < 0) least = max(least, clamp(width / s->ratio));
        if (least > f->y - mine.top) f->y = mine.top + least;
    } else mine.top = f->y + f->gap_up + f->gap_down;
    if (f->marker == e) put_marker(f, mine.top + 14);
    int tall = f->y - mine.top;
    decorate(w, decor, e, s, x, mine.top, width, max(tall, 0));
    if (s->position != P_STATIC) {
        place_pending(w, from, x + g.b[LEFT], mine.top + g.b[TOP], width - g.b[LEFT] - g.b[RIGHT], max(0, tall - g.b[TOP] - g.b[BOTTOM]), false);
        int dx = s->inset[LEFT].kind == L_SET ? px(s->inset[LEFT], full) : -px(s->inset[RIGHT], full), dy = s->inset[TOP].kind == L_SET ? px(s->inset[TOP], 0) : -px(s->inset[BOTTOM], 0);
        shift(w, from, dx, dy);
    }
    if (s->shift_x || s->shift_y || s->shift_x_pct || s->shift_y_pct) shift(w, from, clamp(s->shift_x + s->shift_x_pct * width / 100), clamp(s->shift_y + s->shift_y_pct * tall / 100));
    f->left = old.left; f->right = old.right; f->style = old.style; f->align = old.align; f->high = old.high; f->indent = old.indent;
    if (s->lines) f->lines = old.lines;
    margin(f, g.m[BOTTOM]);
    (void)around;
}

static void element(struct flow *f, struct node *e) {
    const struct style *s = e->style;
    if (!s) return;
    web_stack();
    web_tick(f->w);
    if (outside(s)) {
        int y = f->y + (f->begun ? 0 : f->gap_up + f->gap_down);
        put_pending(f->w, e, f->begun ? clamp(f->x) : f->left, y);
        return;
    }
    if (e->tag == T_br) {
        if (f->begun && f->count) end_line(f);
        else {
            float up, down, line;
            begin_line(f);
            metrics(f->w, f->style, &up, &down, &line);
            f->begun = false;
            f->y += clamp(line);
        }
        if (s->clear) clear_floats(f, s->clear);
        return;
    }
    if (e->tag == T_wbr) return;
    if (s->display == D_CONTENTS) { children(f, e, s); return; }
    if (s->side) { put_float(f, e); return; }
    bool in_line = s->display == D_INLINE_BLOCK || s->display == D_INLINE_FLEX || s->display == D_INLINE_GRID || s->display == D_INLINE_TABLE || (s->display == D_INLINE && is_replaced(e));
    if (in_line) {
        int full = f->right - f->left;
        struct edges g = edges_of(s, full);
        int width = said_width(f->w, e, full, &g);
        if (is_replaced(e)) width = -1;
        else {
            if (width < 0) width = fit_width(f->w, e, full - g.m[LEFT] - g.m[RIGHT]);
            width = limited(s, width, full, &g);
        }
        struct result r = layout(f->w, e, full, width, -1, f->high);
        if (r.w > 0 || r.h > 0) put_box(f, e, r, full);
        return;
    }
    if (s->display != D_INLINE) { block(f, e); return; }
    struct edges g = edges_of(s, f->right - f->left);
    bool shows = s->has_back || g.b[0] || g.b[1] || g.b[2] || g.b[3];
    int before = g.m[LEFT] + g.p[LEFT], after = g.m[RIGHT] + g.p[RIGHT];
    struct range from = here(f->w);
    int x0 = f->left, y0 = f->y;
    if (shows || before) {
        begin_line(f);
        if (f->space && f->count) f->x += f->space_w;
        f->space = false;
        f->x += g.m[LEFT];
        if (shows) new_word(f, W_OPEN, s, e);
        f->x += g.p[LEFT];
    }
    if (f->begun) x0 = clamp(f->x);
    children(f, e, s);
    if (shows || after) {
        begin_line(f);
        f->x += g.p[RIGHT];
        if (shows) new_word(f, W_CLOSE, s, e);
        f->x += g.m[RIGHT];
    }
    if (s->position == P_RELATIVE && f->w->pending_count > from.pending) {
        float up, down, line;
        metrics(f->w, s, &up, &down, &line);
        place_pending(f->w, (struct range){ f->w->item_count, from.pending }, x0, y0, max(0, clamp(f->x) - x0), max(clamp(line), f->y - y0), false);
    }
}

static void children(struct flow *f, struct node *e, const struct style *s) {
    if (e->tag == T_q) text(f, (struct str){ "\xe2\x80\x9c", 3 }, s, e);
    for (struct node *c = kid(e, NULL); c; c = kid(e, c)) {
        if (c->tag) element(f, c);
        else if (c->text.n && !(is_blank(c->text) && !f->begun && s->white < WS_PRE)) text(f, c->text, s, e);
    }
    if (e->tag == T_q) text(f, (struct str){ "\xe2\x80\x9d", 3 }, s, e);
}

static struct flow new_flow(struct web *w, const struct style *s, int width, int high) {
    return (struct flow){ .w = w, .right = width, .high = high, .style = s, .align = s->align, .base = -1, .lines = s->lines ? s->lines : -1, .indent = s->indent };
}
static int close_flow(struct flow *f) {
    end_line(f);
    commit(f);
    for (int i = 0; i < f->float_count; i++) f->y = max(f->y, f->floats[i].y1);
    return max(f->y, 0);
}

/* ---- beside each other ---- */
struct cell {                                   /* of a flex, grid or table */
    struct node *node;                          /* an element, or a text */
    const struct style *style;
    struct edges g;
    int least, most, width, base, order, row, column, rows, columns;
    bool frozen;
    struct result r;
};

/* What is in a flex or grid; a text is one, too. */
static struct cell *cells_of(struct web *w, struct node *e, int full, int *count) {
    struct cell *out = NULL;
    int room = 0;
    bool ordered = false;
    struct node *stack[8], *parent = e, *c = kid(e, NULL);
    int depth = 0;
    *count = 0;
    for (;;) {
        if (!c) { if (!depth) break; c = parent; parent = stack[--depth]; c = kid(parent, c); continue; }
        if (c->tag && c->style && c->style->display == D_CONTENTS && depth < 8) { stack[depth++] = parent; parent = c; c = kid(c, NULL); continue; }
        bool skip = c->tag ? !c->style || c->tag == T_br : is_blank(c->text);
        if (!skip && c->tag && outside(c->style)) { put_pending(w, c, 0, 0); skip = true; }
        if (!skip && *count < 5000) {
            out = web_grow(w, out, &room, *count + 1, sizeof *out);
            struct cell *o = &out[(*count)++];
            *o = (struct cell){ .node = c };
            if (c->tag) {
                measure(w, c);
                o->style = c->style;
                o->g = edges_of(c->style, full);
                o->least = c->least;
                o->most = c->most;
            } else {
                struct style *s = web_alloc(w, sizeof *s);
                *s = (struct style){ .color = parent->style->color, .back = parent->style->back, .size = parent->style->size, .line = parent->style->line, .line_px = parent->style->line_px,
                                     .bold = parent->style->bold, .italic = parent->style->italic, .underline = parent->style->underline, .strike = parent->style->strike, .caps = parent->style->caps,
                                     .invisible = parent->style->invisible, .family = parent->style->family, .align = parent->style->align, .white = parent->style->white, .display = D_BLOCK,
                                     .shrink = 1, .self = AL_AUTO, .justify_self = AL_AUTO };
                struct room r = { 0 };
                room_text(w, &r, c->text, s);
                room_line(&r);
                o->style = s;
                o->least = r.least;
                o->most = max(r.most, r.least);
            }
            o->order = o->style->order;
            ordered |= o->order != 0;
        }
        c = kid(parent, c);
    }
    if (ordered)
        for (int i = 1; i < *count; i++) {
            struct cell one = out[i];
            int k = i;
            while (k && out[k - 1].order > one.order) { out[k] = out[k - 1]; k--; }
            out[k] = one;
        }
    return out;
}

static struct result layout_cell(struct web *w, struct cell *c, int full, int width, int height, int high) {
    if (c->node->tag) return layout(w, c->node, full, width, height, high);
    struct result r = { .from = here(w), .w = width, .decor = -1 };
    struct flow f = new_flow(w, c->style, width, -1);
    text(&f, c->node->text, c->style, c->node->parent);
    r.h = close_flow(&f);
    r.base = f.base;
    return r;
}
static void stretch(struct web *w, struct cell *c, int height) {        /* only its color: what is in it stays */
    if (height <= c->r.h || is_replaced(c->node) || (c->style->max_h.kind == L_SET && !c->style->max_h.pct)) return;
    decorate(w, c->r.decor, c->node, c->style, 0, 0, c->r.w, height);
    c->r.h = height;
}
/* The items of a cell are the last but those of the cells after it. */
static void move_cell(struct web *w, struct cell *cells, int count, int i, int x, int y) {
    struct range from = cells[i].r.from, to = i + 1 < count ? cells[i + 1].r.from : here(w);
    for (int k = from.item; k < to.item; k++) { w->items[k].x += x; w->items[k].y += y; }
    for (int k = from.pending; k < to.pending; k++) { w->pending[k].x += x; w->pending[k].y += y; }
}
static int alignment(const struct cell *c, int items) { return c->style->self == AL_AUTO ? items : c->style->self; }

/* Whether something in it depends on its height, so that it isn't enough to make only its color higher. */
static bool needs_height(const struct node *e, int depth) {
    const struct style *s = e->style;
    if ((s->display == D_FLEX && (s->column ? s->justify != AL_START : s->items == AL_CENTER || s->items == AL_END)) || s->display == D_GRID) return true;
    for (const struct node *c = e->first; c; c = c->next) {
        if (!c->tag || !c->style) continue;
        if (c->style->height.kind == L_SET && c->style->height.pct) return true;
        if (s->display == D_FLEX && (s->column ? c->style->grow > 0 || c->style->margin[TOP].kind == L_AUTO : depth < 2 && needs_height(c, depth + 1))) return true;
        if (c->style->position == P_ABSOLUTE && c->style->inset[BOTTOM].kind == L_SET) return true;
    }
    return false;
}
/* Lays out those cells again that need it, with their height, and so all after the first of them, for they come later in the list. */
static void lay_again(struct web *w, struct cell *c, int count, const int *heights, int full, const int *widths, int high) {
    enum { DEEP = 3 };                          /* each time doubles the work for what is inside */
    int first = 0;
    while (first < count && !heights[first]) first++;
    if (first == count || w->again >= DEEP) return;
    w->again++;
    w->item_count = c[first].r.from.item;
    w->pending_count = c[first].r.from.pending;
    for (int i = first; i < count; i++) c[i].r = layout_cell(w, &c[i], full, widths[i], heights[i] ? heights[i] : -1, high);
    w->again--;
}

static int flex_column(struct web *w, const struct style *s, struct cell *c, int count, int width, int high) {
    int gap = px(s->gap_y, max(high, 0)), total = 0, autos = 0;
    float grows = 0;
    for (int i = 0; i < count; i++) {
        struct edges *g = &c[i].g;
        int al = alignment(&c[i], s->items), room = width - g->m[LEFT] - g->m[RIGHT], wide = -1;
        bool auto_x = c[i].style->margin[LEFT].kind == L_AUTO || c[i].style->margin[RIGHT].kind == L_AUTO;
        if (c[i].node->tag) wide = said_width(w, c[i].node, width, g);
        if (wide < 0) wide = al == AL_STRETCH && !auto_x ? max(room, 0) : max(min(c[i].most, room), min(c[i].least, max(room, 0)));
        wide = limited(c[i].style, wide, width, g);
        int tall = c[i].style->basis.kind == L_SET && !c[i].style->basis.pct && c[i].style->basis.px > 0 ? px(c[i].style->basis, 0) : -1;
        c[i].r = layout_cell(w, &c[i], width, is_replaced(c[i].node) ? -1 : wide, tall, high);
        total += c[i].r.h + g->m[TOP] + g->m[BOTTOM] + (i ? gap : 0);
        grows += c[i].style->grow;
        autos += (c[i].style->margin[TOP].kind == L_AUTO) + (c[i].style->margin[BOTTOM].kind == L_AUTO);
    }
    if (high >= 0 && total > high && w->again < 3) {            /* too much: those that may be cut off or scroll, or said a share of all, get less */
        int more = total - high, can = 0;
        int *heights = web_alloc(w, 2 * count * sizeof *heights), *widths = heights + count;
        for (int i = 0; i < count; i++) {
            const struct style *t = c[i].style;
            widths[i] = is_replaced(c[i].node) ? -1 : c[i].r.w;
            if (c[i].node->tag && t->shrink > 0 && t->min_h.kind == L_AUTO && ((t->height.kind == L_SET && t->height.pct) || t->clip) && !is_replaced(c[i].node)) { heights[i] = max(1, c[i].r.h); can += c[i].r.h; }
        }
        if (can > 0) {
            for (int i = 0; i < count; i++) if (heights[i]) heights[i] = max(1, heights[i] - (int)((int64_t)min(more, can) * heights[i] / can));
            lay_again(w, c, count, heights, width, widths, high);
            total = -gap;
            for (int i = 0; i < count; i++) total += c[i].r.h + c[i].g.m[TOP] + c[i].g.m[BOTTOM] + gap;
        }
    }
    int spare = high >= 0 ? max(0, high - total) : 0, y = 0, between = 0;
    if (spare && grows <= 0 && !autos) {
        if (s->justify == AL_CENTER) y = spare / 2;
        else if (s->justify == AL_END) y = spare;
        else if (s->justify == AL_BETWEEN && count > 1) between = spare / (count - 1);
        else if (s->justify == AL_AROUND) { between = spare / count; y = between / 2; }
        else if (s->justify == AL_EVENLY) { between = spare / (count + 1); y = between; }
    }
    int last = y;
    for (int k = 0; k < count; k++) {
        int i = s->reverse ? count - 1 - k : k;
        struct edges *g = &c[i].g;
        if (spare && grows > 0 && c[i].style->grow > 0) stretch(w, &c[i], c[i].r.h + clamp(spare * c[i].style->grow / grows));
        int al = alignment(&c[i], s->items), room = width - g->m[LEFT] - g->m[RIGHT] - c[i].r.w;
        bool l = c[i].style->margin[LEFT].kind == L_AUTO, r = c[i].style->margin[RIGHT].kind == L_AUTO;
        int x = g->m[LEFT] + (room <= 0 ? 0 : l && r ? room / 2 : l ? room : r ? 0 : al == AL_CENTER ? room / 2 : al == AL_END ? room : 0);
        if (autos && spare && c[i].style->margin[TOP].kind == L_AUTO) y += spare / autos;
        move_cell(w, c, count, i, x, y + g->m[TOP]);
        y += c[i].r.h + g->m[TOP] + g->m[BOTTOM];
        if (autos && spare && c[i].style->margin[BOTTOM].kind == L_AUTO) y += spare / autos;
        last = y;
        y += gap + between;
    }
    return last;
}

static int flex(struct web *w, struct node *e, const struct style *s, int width, int high, int *base) {
    int count;
    struct cell *c = cells_of(w, e, width, &count);
    if (!count) return 0;
    if (s->column) return flex_column(w, s, c, count, width, high);
    int gap = px(s->gap_x, width), gap_y = px(s->gap_y, max(high, 0)), y = 0, needs = -gap;
    for (int i = 0; i < count; i++) {
        const struct style *t = c[i].style;
        struct edges *g = &c[i].g;
        int around = g->p[LEFT] + g->p[RIGHT], own = t->border_box ? 0 : around, said = c[i].node->tag ? said_width(w, c[i].node, width, g) : -1;
        c[i].base = t->basis.kind == L_SET ? max(px(t->basis, width) + own, around) : said >= 0 && t->basis.kind == L_AUTO ? said : c[i].most;
        if (t->min_w.kind == L_SET) c[i].least = px(t->min_w, width) + own;
        else if (t->clip) c[i].least = around;
        else if (said >= 0) c[i].least = min(c[i].least, said);
        if (c[i].node->tag && is_replaced(c[i].node) && said >= 0 && t->shrink <= 0) c[i].least = said;
        if (t->max_w.kind == L_SET) c[i].least = min(c[i].least, px(t->max_w, width) + own);
        needs += (t->shrink > 0 ? min(c[i].least, c[i].base) : c[i].base) + g->m[LEFT] + g->m[RIGHT] + gap;
    }
    bool wraps = s->wrap || (needs > width + width / 50 && s->clip != 1);     /* else some of it would be beside the window */
    struct cell *all = c;
    int left = count, lines = 0;
    while (left > 0) {
        web_tick(w);
        int n = 0, used = 0;
        for (; n < left; n++) {
            int one = max(limited(c[n].style, c[n].base, width, &c[n].g), min(c[n].least, c[n].base)) + c[n].g.m[LEFT] + c[n].g.m[RIGHT] + (n ? gap : 0);
            if (wraps && n && used + one > width) break;
            used += one;
        }
        int fixed = gap * (n - 1);
        for (int i = 0; i < n; i++) { fixed += c[i].g.m[LEFT] + c[i].g.m[RIGHT]; c[i].width = c[i].base; c[i].frozen = false; }
        int sums = fixed;
        for (int i = 0; i < n; i++) sums += c[i].base;
        bool grows = sums < width;
        for (int round = 0; round < 8; round++) {
            float weight = 0, shares = 0;
            int now = fixed;
            for (int i = 0; i < n; i++) {
                now += c[i].frozen ? c[i].width : c[i].base;
                if (!c[i].frozen) { weight += grows ? c[i].style->grow : c[i].style->shrink * c[i].base; shares += grows ? c[i].style->grow : 0; }
            }
            float spare = width - now;
            if (weight <= 0) break;
            if (grows && shares < 1) spare *= shares;
            bool again = false;
            for (int i = 0; i < n; i++) {
                if (c[i].frozen) continue;
                float share = grows ? c[i].style->grow : c[i].style->shrink * c[i].base;
                int want = clamp(c[i].base + spare * share / weight), to = limited(c[i].style, want, width, &c[i].g);
                if (to < c[i].least) to = c[i].least;
                c[i].width = to;
                if (to != want) { c[i].frozen = true; again = true; }
            }
            if (!again) break;
        }
        int total = fixed, tall = 0, autos = 0, top_base = 0;
        for (int i = 0; i < n; i++) {
            int wide = max(c[i].width, 0);
            c[i].r = layout_cell(w, &c[i], width, wide, -1, high);
            total += c[i].r.w;
            tall = max(tall, c[i].r.h + c[i].g.m[TOP] + c[i].g.m[BOTTOM]);
            autos += (c[i].style->margin[LEFT].kind == L_AUTO) + (c[i].style->margin[RIGHT].kind == L_AUTO);
            if (alignment(&c[i], s->items) == AL_BASELINE) top_base = max(top_base, c[i].g.m[TOP] + (c[i].r.base >= 0 ? c[i].r.base : c[i].r.h));
        }
        if (n == left && !lines && high >= 0) tall = max(tall, high);
        int *heights = web_alloc(w, 2 * n * sizeof *heights), *widths = heights + n;
        for (int i = 0; i < n; i++) {
            const struct style *t = c[i].style;
            int room = tall - c[i].g.m[TOP] - c[i].g.m[BOTTOM];
            widths[i] = max(c[i].width, 0);
            if (c[i].node->tag && !is_replaced(c[i].node) && alignment(&c[i], s->items) == AL_STRETCH && t->height.kind == L_AUTO && t->max_h.kind == L_AUTO
                && t->margin[TOP].kind != L_AUTO && t->margin[BOTTOM].kind != L_AUTO && room > 0 && needs_height(c[i].node, 0)) heights[i] = room;
        }
        lay_again(w, c, n, heights, width, widths, high);
        int spare = max(0, width - total), x = 0, between = 0;
        if (spare && !autos) {
            if (s->justify == AL_CENTER) x = spare / 2;
            else if (s->justify == AL_END) x = spare;
            else if (s->justify == AL_BETWEEN && n > 1) between = spare / (n - 1);
            else if (s->justify == AL_AROUND) { between = spare / n; x = between / 2; }
            else if (s->justify == AL_EVENLY) { between = spare / (n + 1); x = between; }
        }
        for (int k = 0; k < n; k++) {
            int i = s->reverse ? n - 1 - k : k;
            struct edges *g = &c[i].g;
            const struct style *t = c[i].style;
            int al = alignment(&c[i], s->items), room = tall - g->m[TOP] - g->m[BOTTOM];
            bool top_auto = t->margin[TOP].kind == L_AUTO, bottom_auto = t->margin[BOTTOM].kind == L_AUTO;
            if (al == AL_STRETCH && t->height.kind == L_AUTO && !top_auto && !bottom_auto) stretch(w, &c[i], room);
            room -= c[i].r.h;
            int dy = room <= 0 ? 0 : top_auto && bottom_auto ? room / 2 : top_auto ? room : bottom_auto ? 0 : al == AL_CENTER ? room / 2 : al == AL_END ? room
                : al == AL_BASELINE ? max(0, min(room, top_base - g->m[TOP] - (c[i].r.base >= 0 ? c[i].r.base : c[i].r.h))) : 0;
            if (autos && t->margin[LEFT].kind == L_AUTO) x += spare / autos;
            move_cell(w, all, (int)(c - all) + n, (int)(c - all) + i, x + g->m[LEFT], y + g->m[TOP] + dy);
            if (c[i].r.base >= 0 && *base < 0) *base = y + g->m[TOP] + dy + c[i].r.base;
            x += g->m[LEFT] + c[i].r.w + g->m[RIGHT] + gap + between;
            if (autos && t->margin[RIGHT].kind == L_AUTO) x += spare / autos;
        }
        y += tall;
        left -= n;
        c += n;
        lines++;
        if (left > 0) y += gap_y;
    }
    return y;
}

/* ---- grids ---- */
static int line_at(const struct style *s, struct line l, bool row, bool end, int count) {      /* which line, from 0; -1: anywhere */
    if (l.at > 0) return l.at - 1;
    if (l.at < 0) return max(0, count + 1 + l.at);
    if (l.name.n && s->areas)
        for (int i = 0; i < s->areas->count; i++) {
            const struct area *a = &s->areas->a[i];
            if (a->name.n > l.name.n || memcmp(a->name.p, l.name.p, a->name.n)) continue;
            struct str rest = { l.name.p + a->name.n, l.name.n - a->name.n };
            if (rest.n && !web_is(rest, "-start") && !web_is(rest, "-end")) continue;
            if (rest.n) end = web_is(rest, "-end");
            return row ? end ? a->r1 : a->r0 : end ? a->c1 : a->c0;
        }
    return -1;
}
static void place_line(const struct style *s, const struct cell *c, bool row, int count, int *at, int *span) {
    const struct line *a = &c->style->place[row ? 0 : 1], *b = &c->style->place[row ? 2 : 3];
    int from = line_at(s, *a, row, false, count), to = line_at(s, *b, row, true, count);
    *span = a->span ? a->span : b->span ? b->span : 1;
    if (from >= 0 && to > from) *span = to - from;
    else if (from < 0 && to >= 0) from = max(0, to - *span);
    else if (from >= 0 && to >= 0 && to < from) { *span = from - to; from = to; }
    *at = from;
}

/* Shares room among tracks. least and most: what is in those that aren't said. */
static void size_tracks(const struct track *t, int count, int *least, int *most, int room, int gap, int *out, bool fills) {
    float shares = 0;
    int used = gap * (count - 1), autos = 0;
    for (int i = 0; i < count; i++) {
        out[i] = t[i].kind == TRACK_LEN ? px(t[i].len, room) : t[i].kind == TRACK_MIN ? least[i] : t[i].kind == TRACK_MAX ? most[i] : t[i].kind == TRACK_FR ? 0 : least[i];
        if (t[i].least.kind == L_SET && t[i].kind != TRACK_FR) out[i] = max(out[i], px(t[i].least, room));
        if (t[i].kind == TRACK_FR) shares += t[i].fr;
        if (t[i].kind == TRACK_AUTO) autos++;
        used += out[i];
    }
    int spare = room - used, wants = 0;
    for (int i = 0; i < count; i++) if (t[i].kind == TRACK_AUTO) wants += max(0, most[i] - least[i]);
    if (spare > 0 && wants) {                   /* those that aren't said get what they want, or a share of what there is */
        int have = min(spare, wants);
        for (int i = 0; i < count; i++) if (t[i].kind == TRACK_AUTO) out[i] += (int)((int64_t)max(0, most[i] - least[i]) * have / wants);
        spare -= have;
    }
    if (shares > 0) {
        bool set[60] = { false };
        float left = shares;
        int have = max(0, spare);
        for (bool again = true; again;) {       /* but none less than it needs */
            again = false;
            for (int i = 0; i < count; i++) {
                if (t[i].kind != TRACK_FR || set[i]) continue;
                int need = t[i].least.kind == L_SET ? px(t[i].least, room) : least[i], want = left > 0 ? clamp(have * t[i].fr / (left < 1 ? 1 : left)) : 0;
                if (want < need) { set[i] = again = true; out[i] = need; have = max(0, have - need); left -= t[i].fr; break; }
                out[i] = want;
            }
        }
    } else if (spare > 0 && autos && fills)
        for (int i = 0; i < count; i++) if (t[i].kind == TRACK_AUTO) out[i] += spare / autos;
}

static int grid(struct web *w, struct node *e, const struct style *s, int width, int high) {
    enum { MOST = 60, ROWS = 2000 };
    int count;
    struct cell *c = cells_of(w, e, width, &count);
    if (!count) return 0;
    int gap = px(s->gap_x, width), gap_y = px(s->gap_y, max(high, 0)), columns = 0;
    struct track t[MOST] = { 0 };
    if (s->columns) {
        const struct tracks *g = s->columns;
        for (int i = 0; i < g->count && columns < MOST; i++) {
            t[columns++] = g->t[i];
            if (i != g->fill) continue;
            int one = g->t[i].least.kind == L_SET ? px(g->t[i].least, width) : g->t[i].kind == TRACK_LEN ? px(g->t[i].len, width) : 200, others = 0;
            for (int k = 0; k < g->count; k++) if (k != i && g->t[k].kind == TRACK_LEN) others += px(g->t[k].len, width) + gap;
            int fit = max(1, min((width - others + gap) / max(one + gap, 1), MOST - g->count));
            if (g->t[i].kind == TRACK_FR && count < fit) fit = max(1, count);
            while (--fit && columns < MOST) t[columns++] = g->t[i];
        }
    }
    if (s->areas) columns = max(columns, s->areas->columns);
    int said = columns;
    for (int i = 0; i < count; i++) {
        int at, span;
        place_line(s, &c[i], false, said, &at, &span);
        columns = max(columns, min((at < 0 ? 0 : at) + span, MOST));
    }
    if (s->flow_column && !s->columns) columns = min(count, MOST);
    columns = max(1, min(columns, MOST));
    /* where each goes */
    uint8_t *taken = web_alloc(w, ROWS * columns);
    int row = 0, column = 0, rows = 0;
    for (int pass = 0; pass < 2; pass++)
        for (int i = 0; i < count; i++) {
            int r, rs, x, cs;
            place_line(s, &c[i], true, s->areas ? s->areas->rows : s->rows ? s->rows->count : 0, &r, &rs);
            place_line(s, &c[i], false, said ? said : columns, &x, &cs);
            cs = min(cs, columns);
            rs = min(rs, 200);
            if (x >= 0) { x = min(x, columns - 1); cs = min(cs, columns - x); }
            if ((r >= 0 && x >= 0) != !pass) continue;
            if (r < 0 || x < 0) {
                int y = r >= 0 ? min(r, ROWS - rs) : row, k = r >= 0 || x >= 0 ? 0 : column;
                if (x >= 0 && r < 0) y = 0;
                for (;; k = 0, y++) {
                    if (y + rs > ROWS) { y = ROWS - rs; k = 0; break; }
                    bool found = false;
                    for (k = x >= 0 ? x : k; k + cs <= columns && !found; k++) {
                        bool free = true;
                        for (int a = 0; a < rs && free; a++) for (int b = 0; b < cs && free; b++) free = !taken[(y + a) * columns + k + b];
                        if (free) { found = true; break; }
                        w->work++;
                        if (x >= 0) break;
                    }
                    if (found) break;
                    if (r >= 0) { k = 0; break; }
                }
                if (r < 0 && x < 0) { row = y; column = k; }
                r = y;
                x = k;
                web_tick(w);
            }
            r = min(r, ROWS - rs);
            for (int a = 0; a < rs; a++) for (int b = 0; b < cs; b++) taken[(r + a) * columns + x + b] = 1;
            c[i].row = r; c[i].rows = rs; c[i].column = x; c[i].columns = cs;
            rows = max(rows, r + rs);
        }
    int least[MOST] = { 0 }, most[MOST] = { 0 }, wide[MOST], left[MOST + 1];
    for (int i = 0; i < count; i++) {
        int around = c[i].g.m[LEFT] + c[i].g.m[RIGHT], a = c[i].least + around, b = c[i].most + around;
        if (c[i].style->min_w.kind == L_SET && !c[i].style->min_w.pct && !c[i].style->min_w.px) a = 0;
        if (c[i].columns == 1) { least[c[i].column] = max(least[c[i].column], a); most[c[i].column] = max(most[c[i].column], b); }
    }
    size_tracks(t, columns, least, most, width, gap, wide, true);
    int all = gap * (columns - 1);
    for (int i = 0; i < columns; i++) all += wide[i];
    if (all > width + width / 50 && s->clip != 1) {      /* too much: the fixed ones keep, the others share */
        int have = max(0, width - gap * (columns - 1));
        for (int i = 0; i < columns; i++) wide[i] = (int)((int64_t)wide[i] * have / max(1, all - gap * (columns - 1)));
        all = width;
    }
    int spare = max(0, width - all), x = s->justify == AL_CENTER ? spare / 2 : s->justify == AL_END ? spare : 0;
    int between = s->justify == AL_BETWEEN && columns > 1 ? spare / (columns - 1) : 0;
    for (int i = 0; i < columns; i++) { left[i] = x; x += wide[i] + gap + between; }
    int *tall = web_alloc(w, (rows + 1) * sizeof *tall), *top = web_alloc(w, (rows + 1) * sizeof *top);
    for (int i = 0; i < count; i++) {
        struct edges *g = &c[i].g;
        int last = c[i].column + c[i].columns - 1, room = left[last] + wide[last] - left[c[i].column] - g->m[LEFT] - g->m[RIGHT];
        int al = c[i].style->justify_self == AL_AUTO ? s->justify_items : c[i].style->justify_self, own = c[i].node->tag ? said_width(w, c[i].node, room, g) : -1;
        if (own < 0) own = al == AL_STRETCH ? max(room, 0) : max(min(c[i].most, room), min(c[i].least, max(room, 0)));
        own = limited(c[i].style, own, max(room, 0), g);
        c[i].width = c[i].node->tag && is_replaced(c[i].node) && al != AL_STRETCH ? -1 : own;
        c[i].r = layout_cell(w, &c[i], max(room, 0), c[i].width, -1, -1);
        if (c[i].rows == 1) tall[c[i].row] = max(tall[c[i].row], c[i].r.h + g->m[TOP] + g->m[BOTTOM]);
        web_tick(w);
    }
    float shares = 0;
    int total = gap_y * (rows - 1);
    for (int i = 0; i < rows; i++) {
        const struct track *k = s->rows && i < s->rows->count ? &s->rows->t[i] : s->auto_rows ? &s->auto_rows->t[(i - (s->rows ? min(i, s->rows->count) : 0)) % s->auto_rows->count] : NULL;
        if (k && k->kind == TRACK_LEN && (!k->len.pct || high >= 0)) tall[i] = max(tall[i], px(k->len, max(high, 0)));
        if (k && k->least.kind == L_SET && !k->least.pct) tall[i] = max(tall[i], px(k->least, 0));
        if (k && k->kind == TRACK_FR) shares += k->fr;
    }
    for (int i = 0; i < count; i++) {
        if (c[i].rows < 2) continue;
        int have = gap_y * (c[i].rows - 1), need = c[i].r.h + c[i].g.m[TOP] + c[i].g.m[BOTTOM], last = c[i].row + c[i].rows - 1;
        for (int k = c[i].row; k <= last; k++) have += tall[k];
        if (need > have) tall[last] += need - have;
    }
    for (int i = 0; i < rows; i++) total += tall[i];
    if (high > total && shares > 0 && s->rows)
        for (int i = 0, more = high - total; i < rows && i < s->rows->count; i++) if (s->rows->t[i].kind == TRACK_FR) tall[i] += clamp(more * s->rows->t[i].fr / shares);
    int y = 0;
    for (int i = 0; i < rows; i++) { top[i] = y; y += tall[i] + gap_y; }
    y -= gap_y;
    for (int i = 0, done = 0; i < count && w->again < 3; i++) {     /* as in lay_again, but each has its own room */
        const struct style *t = c[i].style;
        int last = c[i].row + c[i].rows - 1, room = top[last] + tall[last] - top[c[i].row] - c[i].g.m[TOP] - c[i].g.m[BOTTOM], end = c[i].column + c[i].columns - 1;
        bool higher = c[i].node->tag && !is_replaced(c[i].node) && alignment(&c[i], s->items) == AL_STRETCH && t->height.kind == L_AUTO && t->max_h.kind == L_AUTO && room > 0
            && needs_height(c[i].node, 0);
        if (!higher && !done) continue;
        if (!done++) { w->item_count = c[i].r.from.item; w->pending_count = c[i].r.from.pending; }
        w->again++;
        c[i].r = layout_cell(w, &c[i], max(0, left[end] + wide[end] - left[c[i].column] - c[i].g.m[LEFT] - c[i].g.m[RIGHT]), c[i].width, higher ? room : -1, -1);
        w->again--;
    }
    for (int i = 0; i < count; i++) {
        struct edges *g = &c[i].g;
        int last = c[i].row + c[i].rows - 1, room = top[last] + tall[last] - top[c[i].row] - g->m[TOP] - g->m[BOTTOM], al = alignment(&c[i], s->items);
        if (al == AL_STRETCH && c[i].style->height.kind == L_AUTO) stretch(w, &c[i], room);
        int dy = room <= c[i].r.h ? 0 : al == AL_CENTER ? (room - c[i].r.h) / 2 : al == AL_END ? room - c[i].r.h : 0, end = c[i].column + c[i].columns - 1;
        int beside = left[end] + wide[end] - left[c[i].column] - g->m[LEFT] - g->m[RIGHT] - c[i].r.w, jl = c[i].style->justify_self == AL_AUTO ? s->justify_items : c[i].style->justify_self;
        bool al_ = c[i].style->margin[LEFT].kind == L_AUTO, ar = c[i].style->margin[RIGHT].kind == L_AUTO;
        int dx = beside <= 0 ? 0 : (al_ && ar) || jl == AL_CENTER ? beside / 2 : al_ || jl == AL_END ? beside : 0;
        move_cell(w, c, count, i, left[c[i].column] + g->m[LEFT] + dx, top[c[i].row] + g->m[TOP] + dy);
    }
    return max(y, 0);
}

/* ---- tables ---- */
struct row { struct node *node; int first, count, height; };
struct table { struct cell *cells; struct row *rows; struct node **captions; int cell_count, row_count, caption_count, columns, spacing; int least[100], most[100]; float share[100]; };
enum { COLUMNS = 100 };

static void add_cell(struct web *w, struct table *t, struct node *e, int *cell_room, int *until, int *x) {
    if (t->cell_count >= 20000) return;
    int row = t->row_count - 1, spans = max(1, min(web_int(web_get(e, A_colspan), 1), COLUMNS)), rows = max(1, min(web_int(web_get(e, A_rowspan), 1), 500));
    while (*x < COLUMNS && until[*x] > row) ++*x;
    if (*x >= COLUMNS) *x = COLUMNS - 1;
    spans = min(spans, COLUMNS - *x);
    t->cells = web_grow(w, t->cells, cell_room, t->cell_count + 1, sizeof *t->cells);
    struct cell *c = &t->cells[t->cell_count++];
    *c = (struct cell){ .node = e, .style = e->style, .row = row, .column = *x, .rows = rows, .columns = spans };
    for (int i = 0; i < spans; i++) until[*x + i] = max(until[*x + i], row + rows);
    *x += spans;
    t->columns = max(t->columns, *x);
    t->rows[row].count++;
}
static void add_row(struct web *w, struct table *t, struct node *e, int *row_room) {
    t->rows = web_grow(w, t->rows, row_room, t->row_count + 1, sizeof *t->rows);
    t->rows[t->row_count++] = (struct row){ .node = e, .first = t->cell_count };
}
static void read_rows(struct web *w, struct table *t, struct node *e, int *cell_room, int *row_room, int *until, int depth) {
    int x = 0;
    bool open = false;
    for (struct node *c = kid(e, NULL); c && t->row_count < 5000; c = kid(e, c)) {
        if (!c->tag || !c->style || c->style->display == D_COLUMN) continue;
        if (outside(c->style)) { put_pending(w, c, 0, 0); continue; }
        int d = c->style->display;
        if (d == D_CAPTION) { if (t->caption_count < 4) t->captions[t->caption_count++] = c; }
        else if (d == D_ROW_GROUP && depth < 4) { read_rows(w, t, c, cell_room, row_room, until, depth + 1); open = false; }
        else if (d == D_ROW) {
            add_row(w, t, c, row_room);
            open = false;
            x = 0;
            for (struct node *k = kid(c, NULL); k; k = kid(c, k)) if (k->tag && k->style && !outside(k->style)) add_cell(w, t, k, cell_room, until, &x);
            x = 0;
        } else {                                /* a cell without a row, or something else: as if there were one */
            if (!open || d != D_CELL) { add_row(w, t, NULL, row_room); open = d == D_CELL; x = 0; }
            add_cell(w, t, c, cell_room, until, &x);
        }
    }
}
static struct table *read_table(struct web *w, struct node *e) {
    struct table *t = web_alloc(w, sizeof *t);
    int cell_room = 0, row_room = 0, until[COLUMNS] = { 0 }, before = w->pending_count;
    t->captions = web_alloc(w, 4 * sizeof *t->captions);
    read_rows(w, t, e, &cell_room, &row_room, until, 0);
    w->pending_count = before;                  /* table() adds them */
    t->spacing = e->style->collapse || e->style->display < D_TABLE ? 0 : clamp(e->style->spacing);
    for (int i = 0; i < COLUMNS; i++) t->share[i] = -1;
    for (int once = 1; once >= 0; once--)       /* first the cells of one column */
        for (int i = 0; i < t->cell_count; i++) {
            struct cell *c = &t->cells[i];
            if ((c->columns == 1) != once) continue;
            measure(w, c->node);
            c->least = c->node->least;
            c->most = c->node->most;
            if (c->style->white == WS_NOWRAP) c->least = c->most;
            if (once && c->style->width.kind == L_SET && c->style->width.pct) t->share[c->column] = c->style->width.pct > t->share[c->column] ? c->style->width.pct : t->share[c->column];
            int a = -t->spacing, b = -t->spacing, last = c->column + c->columns;
            for (int k = c->column; k < last; k++) { a += t->least[k] + t->spacing; b += t->most[k] + t->spacing; }
            for (int k = c->column, n = c->columns; k < last; k++, n--) {
                int more = max(0, c->least - a) / n, want = max(0, c->most - b) / n;
                t->least[k] += more; a += more;
                t->most[k] += want; b += want;
                t->most[k] = max(t->most[k], t->least[k]);
            }
        }
    return t;
}
static void table_room(struct web *w, struct table *t, int *least, int *most) {
    *least = *most = t->spacing * (t->columns + 1);
    for (int i = 0; i < t->columns; i++) { *least += t->least[i]; *most += t->most[i]; }
    for (int i = 0; i < t->caption_count; i++) { measure(w, t->captions[i]); *least = max(*least, t->captions[i]->least); }
}
static int table(struct web *w, struct node *e, int width, int *base) {
    struct table *t = read_table(w, e);
    int y = 0, gap = t->spacing, n = t->columns, wide[COLUMNS] = { 0 }, left[COLUMNS + 1];
    for (struct node *c = kid(e, NULL); c; c = kid(e, c)) if (c->tag && c->style && outside(c->style)) put_pending(w, c, 0, 0);
    for (int i = 0; i < t->caption_count; i++) {
        struct node *c = t->captions[i];
        struct edges g = edges_of(c->style, width);
        struct result r = layout(w, c, width, max(0, width - g.m[LEFT] - g.m[RIGHT]), -1, -1);
        shift(w, r.from, g.m[LEFT], y + g.m[TOP]);
        y += r.h + g.m[TOP] + g.m[BOTTOM];
    }
    if (!t->row_count || !n) return y;
    int room = max(0, width - gap * (n + 1)), least = 0, most = 0;
    for (int i = 0; i < n; i++) {
        if (t->share[i] >= 0) { int x = max(t->least[i], clamp(room * (t->share[i] > 100 ? 100 : t->share[i]) / 100)); t->most[i] = x; }
        least += t->least[i];
        most += t->most[i];
    }
    if (most <= room) {                         /* what is left goes to those that didn't say how wide they are */
        int open = 0, spare = room - most, given = 0;
        for (int i = 0; i < n; i++) if (t->share[i] < 0) open += t->most[i];
        for (int i = 0; i < n; i++) {
            int more = open ? t->share[i] < 0 ? (int)((int64_t)spare * t->most[i] / open) : 0 : most ? (int)((int64_t)spare * t->most[i] / most) : spare / n;
            wide[i] = t->most[i] + more;
            given += more;
        }
        wide[n - 1] += spare - given;
    } else if (least <= room)
        for (int i = 0; i < n; i++) wide[i] = t->least[i] + (int)((int64_t)(room - least) * (t->most[i] - t->least[i]) / max(1, most - least));
    else for (int i = 0; i < n; i++) wide[i] = (int)((int64_t)t->least[i] * room / max(1, least));
    left[0] = gap;
    for (int i = 0; i < n; i++) left[i + 1] = left[i] + wide[i] + gap;
    int *decor = web_alloc(w, t->row_count * sizeof *decor), *top = web_alloc(w, (t->row_count + 1) * sizeof *top);
    for (int i = 0; i < t->row_count; i++) {
        decor[i] = t->rows[i].node ? reserve(w, t->rows[i].node, t->rows[i].node->style) : -1;
        t->rows[i].height = t->rows[i].node ? px(t->rows[i].node->style->height, 0) : 0;
    }
    for (int i = 0; i < t->cell_count; i++) {
        struct cell *c = &t->cells[i];
        c->rows = min(c->rows, t->row_count - c->row);
        int last = c->column + c->columns, inner = left[last] - gap - left[c->column];
        c->r = layout(w, c->node, inner, is_replaced(c->node) ? -1 : inner, -1, -1);
        if (c->rows == 1) t->rows[c->row].height = max(t->rows[c->row].height, c->r.h);
        web_tick(w);
    }
    for (int i = 0; i < t->cell_count; i++) {
        struct cell *c = &t->cells[i];
        int have = gap * (c->rows - 1);
        if (c->rows < 2) continue;
        for (int k = 0; k < c->rows; k++) have += t->rows[c->row + k].height;
        if (c->r.h > have) t->rows[c->row + c->rows - 1].height += c->r.h - have;
    }
    y += gap;
    for (int i = 0; i < t->row_count; i++) {
        top[i] = y;
        if (t->rows[i].node) decorate(w, decor[i], t->rows[i].node, t->rows[i].node->style, gap, y, left[n] - 2 * gap, t->rows[i].height);
        y += t->rows[i].height + gap;
    }
    for (int i = 0; i < t->cell_count; i++) {
        struct cell *c = &t->cells[i];
        int last = c->row + c->rows - 1, high = top[last] + t->rows[last].height - top[c->row], before = c->r.h, va = c->style->valign;
        if (va == VA_BASE && c->row < t->row_count && t->rows[c->row].node) { int of_row = t->rows[c->row].node->style->valign; va = of_row ? of_row : e->style->display >= D_TABLE && c->node->tag != T_div ? VA_MIDDLE : VA_TOP; }
        stretch(w, c, high);
        int by = va == VA_MIDDLE ? max(0, high - before) / 2 : va == VA_BOTTOM ? max(0, high - before) : 0;
        struct range from = c->r.from, to = i + 1 < t->cell_count ? t->cells[i + 1].r.from : here(w);
        for (int k = from.item; k < to.item; k++) {
            w->items[k].x += left[c->column];
            w->items[k].y += top[c->row] + (c->r.decor >= 0 && k >= c->r.decor && k < c->r.decor + DECOR ? 0 : by);
        }
        for (int k = from.pending; k < to.pending; k++) { w->pending[k].x += left[c->column]; w->pending[k].y += top[c->row] + by; }
        if (*base < 0 && c->r.base >= 0) *base = top[c->row] + by + c->r.base;
    }
    return y;
}

/* ---- any box ---- */
static void replaced(struct web *w, struct node *e, struct result *r, int full, int width, int height, int high, const struct edges *g) {
    const struct style *s = e->style;
    int inner_w, inner_h;
    bool words;
    replaced_size(w, e, full, high, &inner_w, &inner_h, &words);
    if (width >= 0 && width - g->p[LEFT] - g->p[RIGHT] != inner_w) {
        int to = max(0, width - g->p[LEFT] - g->p[RIGHT]);
        if (inner_w > 0 && e->tag != T_input && e->tag != T_textarea && e->tag != T_iframe && !(s->height.kind == L_SET && (!s->height.pct || high >= 0))) inner_h = clamp((float)inner_h * to / inner_w);
        inner_w = to;
    }
    if (height >= 0) inner_h = max(0, height - g->p[TOP] - g->p[BOTTOM]);
    if (words) {
        struct flow f = new_flow(w, s, max(inner_w > 0 ? inner_w : min(full, 400), 30), -1);
        if (e->tag == T_img) text(&f, web_trim(web_get(e, A_alt)), s, e);
        else text(&f, (struct str){ "[frame]", 7 }, s, e);
        inner_w = max(inner_w, f.y ? f.right : clamp(f.x));
        inner_h = max(inner_h, close_flow(&f));
        r->base = f.base;
    } else if (inner_w > 0 && inner_h > 0 && !s->invisible) {
        bool field = e->tag == T_input || e->tag == T_textarea;
        struct item *i = add(w, field ? I_FIELD : e->tag == T_svg ? I_SVG : e->tag == T_iframe ? I_FRAME : I_PICTURE, e);
        i->w = inner_w;
        i->h = inner_h;
        i->color = s->back;
        i->text = e->tag == T_svg ? e->text : field || e->tag == T_iframe ? (struct str){ "", 0 } : web_picture_address(e);
        if (!field && e->tag != T_svg && e->tag != T_iframe && (!i->text.n || inner_w < 3 || inner_h < 3)) i->kind = I_GONE;
        if (field) r->base = inner_h - 7;
    }
    r->w = inner_w + g->p[LEFT] + g->p[RIGHT];
    r->h = inner_h + g->p[TOP] + g->p[BOTTOM];
}

/* An element as a box at 0, 0. full: the width that % means; width, height: with padding and border, or -1; high: the height that % means, or -1. */
static struct result layout(struct web *w, struct node *e, int full, int width, int height, int high) {
    web_stack();
    web_tick(w);
    const struct style *s = e->style;
    struct edges g = indented(e, full);
    struct result r = { .from = here(w), .base = -1 };
    r.decor = reserve(w, e, s);
    struct range inside = here(w);
    int own = s->border_box ? 0 : g.p[TOP] + g.p[BOTTOM], around = g.p[TOP] + g.p[BOTTOM];
    bool said = false;
    if (is_replaced(e)) replaced(w, e, &r, full, width, height, high, &g);
    else {
        if (width < 0) { width = said_width(w, e, full, &g); if (width < 0) width = fit_width(w, e, full); width = limited(s, width, full, &g); }
        said = height >= 0;
        if (!said && s->height.kind == L_SET && (!s->height.pct || high >= 0)) { height = max(px(s->height, high) + own, around); said = true; }
        if (!said && s->ratio > 0) height = clamp(width / s->ratio);
        int most = s->max_h.kind == L_SET && (!s->max_h.pct || high >= 0) ? px(s->max_h, high) + own : -1, least = s->min_h.kind == L_SET && (!s->min_h.pct || high >= 0) ? px(s->min_h, high) + own : 0;
        if (most >= 0 && height > most) height = most;
        height = height >= 0 || least ? max(height, least) : height;
        int inner = max(0, width - g.p[LEFT] - g.p[RIGHT]), inner_h = height >= 0 ? max(0, height - around) : -1, tall;
        if (s->display == D_FLEX || s->display == D_INLINE_FLEX) tall = flex(w, e, s, inner, inner_h, &r.base);
        else if (s->display == D_GRID || s->display == D_INLINE_GRID) tall = grid(w, e, s, inner, inner_h);
        else if (s->display == D_TABLE || s->display == D_INLINE_TABLE || loose_cells(e)) tall = table(w, e, inner, &r.base);
        else {
            struct flow f = new_flow(w, s, inner, inner_h);
            if (e->tag == T_input) text(&f, label_of(e), s, e);
            else if (e->tag == T_select) {
                int n = 0;
                f.right = max(0, f.right - 14);
                text(&f, first_text(web_option(e, &n)), s, e);
                end_line(&f);
                f.right += 14;
                struct item *i = add(w, I_TEXT, e);
                i->text = (struct str){ "\xe2\x96\xbc", 3 };
                i->size = 80;
                i->x = inner - 9;
                i->w = 8;
                i->y = max(f.base, 11) - 1;
                i->color = 0xFF606874;
            } else children(&f, e, s);
            tall = close_flow(&f);
            r.base = f.base;
            if (f.cut && s->lines && f.lines == 0) {    /* line-clamp */
                for (int i = w->item_count - 1; i >= inside.item; i--)
                    if (w->items[i].kind == I_TEXT) {
                        struct item *o = &w->items[i];
                        char *copy = web_alloc(w, o->text.n + 4);
                        memcpy(copy, o->text.p, o->text.n);
                        memcpy(copy + o->text.n, "\xe2\x80\xa6", 3);
                        o->text = (struct str){ copy, o->text.n + 3 };
                        break;
                    }
            }
            if ((e->tag == T_button || e->tag == T_input || e->tag == T_select) && inner_h > tall) {
                int down = (inner_h - tall) / 2;
                shift(w, inside, 0, down);
                if (r.base >= 0) r.base += down;
                tall = inner_h;
            }
        }
        shift(w, inside, g.p[LEFT], g.p[TOP]);
        if (r.base >= 0) r.base += g.p[TOP];
        r.w = width;
        r.h = tall + around;
        bool clips = s->clip == 1 || (s->clip == 2 && outside(s) && height > 40), cuts = clips && ((said || s->ratio > 0) || (most >= 0 && r.h > most));
        if (height > r.h || (cuts && height >= 0)) r.h = height;
        if (cuts && most >= 0 && r.h > most) r.h = most;
        if (clips) clip(w, inside.item, g.b[LEFT], cuts ? g.b[TOP] : -FAR, r.w - g.b[RIGHT], cuts ? r.h - g.b[BOTTOM] : FAR, s->ellipsis);
    }
    if (r.base >= 0 && is_replaced(e)) r.base += g.p[TOP];
    if (is_replaced(e)) shift(w, inside, g.p[LEFT], g.p[TOP]);
    r.h = min(r.h, FAR);
    decorate(w, r.decor, e, s, 0, 0, r.w, r.h);
    if (s->position != P_STATIC) {
        int before = w->item_count;
        place_pending(w, (struct range){ r.from.item, inside.pending }, g.b[LEFT], g.b[TOP], max(0, r.w - g.b[LEFT] - g.b[RIGHT]), max(0, r.h - g.b[TOP] - g.b[BOTTOM]), false);
        if (s->clip == 1 && w->item_count > before) clip(w, before, g.b[LEFT], g.b[TOP], r.w - g.b[RIGHT], r.h - g.b[BOTTOM], false);
        if (s->position == P_RELATIVE)
            shift(w, r.from, s->inset[LEFT].kind == L_SET ? px(s->inset[LEFT], full) : -px(s->inset[RIGHT], full), s->inset[TOP].kind == L_SET ? px(s->inset[TOP], max(high, 0)) : -px(s->inset[BOTTOM], max(high, 0)));
    }
    if (s->shift_x || s->shift_y || s->shift_x_pct || s->shift_y_pct) shift(w, r.from, clamp(s->shift_x + s->shift_x_pct * r.w / 100), clamp(s->shift_y + s->shift_y_pct * r.h / 100));
    return r;
}

void web_picture_box(struct web *w, struct node *e, int *width, int *height) {
    bool words;
    *width = *height = 0;
    if (e->style) replaced_size(w, e, 1000, 1000, width, height, &words);
}
bool web_sized(struct web *w, struct node *e) {
    int state = e->picture, pw = e->pic_w, ph = e->pic_h, a, b, c, d;
    struct str width = web_get(e, A_width), height = web_get(e, A_height);
    if (width.n && height.n && *width.p >= '1' && *width.p <= '9' && *height.p >= '1' && *height.p <= '9') return true;    /* the page says it, or at least the shape */
    e->picture = 1;
    e->pic_w = 31; e->pic_h = 97;
    web_picture_box(w, e, &a, &b);
    e->pic_w = 97; e->pic_h = 31;
    web_picture_box(w, e, &c, &d);
    e->picture = state;
    e->pic_w = pw; e->pic_h = ph;
    return a == c && b == d;
}

/* What has no box of its own, such as a link in a text, is where the things in it are. */
static void find_boxes(struct web *w) {
    for (int i = 0; i < w->item_count; i++) {
        const struct item *t = &w->items[i];
        int top = t->kind == I_TEXT ? t->y - t->size / 11 : t->y, bottom = t->kind == I_TEXT ? t->y + t->size / 40 : t->y + t->h;
        for (struct node *e = t->node; e && !e->boxed; e = e->parent) {
            int *b = e->box, right = max(b[0] + b[2], t->x + t->w), low = max(b[1] + b[3], bottom);
            if (!b[2] && !b[3]) { b[0] = t->x; b[1] = top; b[2] = t->w; b[3] = bottom - top; continue; }
            b[0] = min(b[0], t->x);
            b[1] = min(b[1], top);
            b[2] = right - b[0];
            b[3] = low - b[1];
        }
    }
}

void web_layout(struct web *w) {
    w->item_count = w->pending_count = w->again = 0;
    for (int i = 0; i < w->order_count; i++) {
        struct node *e = w->order[i];
        e->least = e->most = -1;
        e->boxed = false;
        memset(e->box, 0, sizeof e->box);
        for (int k = 0; k < 2; k++) if (e->extra[k]) e->extra[k]->least = e->extra[k]->most = -1;
    }
    if (!w->root->style || !w->body->style) { w->total = 0; return; }
    struct range from = here(w);
    struct flow f = new_flow(w, w->root->style, w->width, w->height);
    block(&f, w->body);
    int high = close_flow(&f);
    place_pending(w, from, 0, 0, w->width, max(high, w->height), true);
    /* what is outside isn't there */
    int n = 0, bottom = high;
    for (int i = 0; i < w->item_count; i++) {
        struct item *t = &w->items[i];
        int top = t->kind == I_TEXT ? t->y - t->size / 10 : t->y;
        if (t->kind == I_BOX) {
            struct node *e = t->node;           /* laid out more than once: the last one counts */
            e->boxed = true;
            e->box[0] = t->x; e->box[1] = t->y; e->box[2] = t->w; e->box[3] = t->h;
            continue;
        }
        if (t->kind == I_GONE || t->x + t->w <= 0 || t->x >= w->width + 200 || t->y < 0 || top > FAR) continue;
        bottom = max(bottom, t->kind == I_TEXT ? t->y + t->size / 40 : t->y + t->h);
        w->items[n++] = *t;
    }
    w->item_count = n;
    w->total = min(bottom, FAR);
    if (w->scripting) find_boxes(w);
}
