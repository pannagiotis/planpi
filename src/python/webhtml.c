/* Reads HTML, however careless, into a tree. */
#include <string.h>
#include "web.h"
#include "webtables.h"

static bool space(char c) { return c == ' ' || c == '\n' || c == '\t' || c == '\r' || c == '\f'; }
static char lower(char c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }
static bool letter(char c) { c = lower(c); return c >= 'a' && c <= 'z'; }
static bool digit(char c) { return c >= '0' && c <= '9'; }

/* ---- names ---- */
static uint32_t hash(const char *p, int n) {
    uint32_t h = 2166136261u;
    while (n--) h = (h ^ (uint8_t)*p++) * 16777619u;
    return h ^ h >> 15;
}

static int *slot(struct web *w, const char *p, int n) {
    for (uint32_t i = hash(p, n);; i++) {
        int *s = &w->name_slots[i & (w->slot_count - 1)];
        if (!*s || (w->names[*s].s.n == n && !memcmp(w->names[*s].s.p, p, n))) return s;
    }
}

int web_find_name(struct web *w, const char *p, int n) { return *slot(w, p, n); }

int web_name(struct web *w, const char *p, int n) {
    if (!w->name_slots) {
        w->slot_count = 1024;
        w->name_slots = web_alloc(w, w->slot_count * sizeof(int));
        w->name_count = 1;
        w->names = web_grow(w, NULL, &w->name_room, 512, sizeof *w->names);
        static const char *const fixed[] = {
#define X(n) #n,
            TAGS(X) ATTRIBUTES(X)
#undef X
            "data-src", "data-original", "data-srcset", "data-lazy-src", "http-equiv"
        };
        for (size_t i = 0; i < sizeof fixed / sizeof *fixed; i++) {     /* some are tags and attributes: those have two numbers */
            struct str s = { fixed[i], strlen(fixed[i]) };
            int *to = slot(w, s.p, s.n);
            w->names[w->name_count].s = s;
            if (!*to) *to = w->name_count;
            w->name_count++;
        }
    }
    int *s = slot(w, p, n);
    if (*s) return *s;
    if (w->name_count * 2 > w->slot_count) {
        w->name_slots = web_alloc(w, w->slot_count * 2 * sizeof(int));
        w->slot_count *= 2;
        for (int i = 1; i < w->name_count; i++) {
            int *to = slot(w, w->names[i].s.p, w->names[i].s.n);
            if (!*to) *to = i;
        }
        s = slot(w, p, n);
    }
    w->names = web_grow(w, w->names, &w->name_room, w->name_count + 1, sizeof *w->names);
    char *copy = web_alloc(w, n + 1);
    memcpy(copy, p, n);
    w->names[w->name_count].s = (struct str){ copy, n };
    return *s = w->name_count++;
}

/* The number of an attribute's name: those that are also tags are known by their second number. */
static int attribute_name(struct web *w, const char *p, int n) {
    int name = web_name(w, p, n);
    if (name >= T_LAST) return name;
    for (int i = T_LAST; i < NAMES_FIXED; i++)
        if (w->names[i].s.n == n && !memcmp(w->names[i].s.p, p, n)) return i;
    return name;
}
int web_attribute_name(struct web *w, const char *p, int n) {
    int name = web_find_name(w, p, n);
    return name && name < T_LAST ? attribute_name(w, p, n) : name;
}

const struct str *web_attr(const struct node *e, int name) {
    for (int i = 0; i < e->attr_count; i++) if (e->attrs[i].name == name) return &e->attrs[i].value;
    return NULL;
}
struct str web_get(const struct node *e, int name) {
    const struct str *s = web_attr(e, name);
    return s ? *s : (struct str){ "", 0 };
}
bool web_is(struct str s, const char *word) {
    int i = 0;
    for (; i < s.n && word[i]; i++) if (lower(s.p[i]) != word[i]) return false;
    return i == s.n && !word[i];
}
struct str web_trim(struct str s) {
    while (s.n && space(*s.p)) s.p++, s.n--;
    while (s.n && space(s.p[s.n - 1])) s.n--;
    return s;
}
int web_int(struct str s, int otherwise) {
    s = web_trim(s);
    bool minus = s.n && *s.p == '-';
    int v = 0, i = minus;
    for (; i < s.n && i < 8 && digit(s.p[i]); i++) v = v * 10 + s.p[i] - '0';
    if (i == minus || (i < s.n && s.p[i] == '%')) return otherwise;
    return minus ? -v : v;
}

/* ---- characters ---- */
char *web_put_utf8(char *to, uint32_t c) {
    if (c < 0x80) *to++ = c;
    else if (c < 0x800) { *to++ = 0xC0 | c >> 6; *to++ = 0x80 | (c & 63); }
    else if (c < 0x10000) { *to++ = 0xE0 | c >> 12; *to++ = 0x80 | (c >> 6 & 63); *to++ = 0x80 | (c & 63); }
    else { *to++ = 0xF0 | c >> 18; *to++ = 0x80 | (c >> 12 & 63); *to++ = 0x80 | (c >> 6 & 63); *to++ = 0x80 | (c & 63); }
    return to;
}

uint32_t web_utf8(const char **p, const char *end) {
    const uint8_t *s = (const uint8_t *)*p;
    uint32_t c = *s;
    int more = c < 0x80 ? 0 : c >= 0xC2 && c < 0xE0 ? 1 : c >= 0xE0 && c < 0xF0 ? 2 : c >= 0xF0 && c < 0xF5 ? 3 : -1;
    if (more <= 0) { ++*p; return more ? 0xFFFD : c; }
    if (end - *p <= more) { ++*p; return 0xFFFD; }
    c &= 63 >> more;
    for (int i = 1; i <= more; i++) {
        if ((s[i] & 0xC0) != 0x80) { ++*p; return 0xFFFD; }
        c = c << 6 | (s[i] & 63);
    }
    *p += more + 1;
    return c < 0x80 || (more == 2 && c < 0x800) || (more == 3 && c < 0x10000) || (c >= 0xD800 && c < 0xE000) || c > 0x10FFFF ? 0xFFFD : c;
}

static int entity(const char *p, int n) {
    int lo = 0, hi = sizeof entities / sizeof *entities;
    while (lo < hi) {
        int mid = (lo + hi) / 2;
        const char *e = entities[mid].name;
        int i = 0;
        while (i < n && e[i] == p[i]) i++;
        int d = i == n ? -(e[n] != 0) : (uint8_t)p[i] - (uint8_t)e[i];
        if (!d) return entities[mid].code;
        if (d < 0) hi = mid; else lo = mid + 1;
    }
    return 0;
}

struct str web_unescape(struct web *w, struct str s, bool attribute) {
    static const uint16_t windows[32] = { 8364, 0, 8218, 402, 8222, 8230, 8224, 8225, 710, 8240, 352, 8249, 338, 0, 381, 0, 0, 8216, 8217, 8220, 8221,
                                          8226, 8211, 8212, 732, 8482, 353, 8250, 339, 0, 382, 376 };
    const char *amp = memchr(s.p, '&', s.n);
    if (!amp) return s;
    char *out = web_alloc(w, s.n + 1), *to = out;       /* never longer: the shortest are &#8; and &lt */
    const char *p = s.p, *end = s.p + s.n;
    while (p < end) {
        if (*p != '&') { *to++ = *p++; continue; }
        const char *q = p + 1;
        uint32_t c = 0;
        if (q < end && *q == '#') {
            q++;
            bool hex = q < end && lower(*q) == 'x';
            if (hex) q++;
            const char *from = q;
            for (; q < end && (digit(*q) || (hex && lower(*q) >= 'a' && lower(*q) <= 'f')); q++)
                if (c < 0x200000) c = c * (hex ? 16 : 10) + (digit(*q) ? *q - '0' : lower(*q) - 'a' + 10);
            if (q == from) { *to++ = *p++; continue; }
            if (c >= 128 && c < 160 && windows[c - 128]) c = windows[c - 128];
            if (!c || c > 0x10FFFF || (c >= 0xD800 && c < 0xE000)) c = 0xFFFD;
            if (q < end && *q == ';') q++;
            char buf[4];
            int n = web_put_utf8(buf, c) - buf;
            if (n > q - p) n = q - p;
            memcpy(to, buf, n);
            to += n;
            p = q;
            continue;
        }
        while (q < end && q - p < 12 && (letter(*q) || digit(*q))) q++;
        int n = q - p - 1;
        if (n && q < end && *q == ';') { c = entity(p + 1, n); q++; }
        else for (n = n < 6 ? n : 6; n > 1; n--) {      /* &amp without ; is allowed for the old ones */
            c = entity(p + 1, n);
            if ((c >= 160 && c < 256) || c == 34 || c == 38 || c == 60 || c == 62) {
                q = p + 1 + n;
                if (attribute && q < end && (*q == '=' || letter(*q) || digit(*q))) c = 0;      /* in ?a=1&copy=2 it isn't meant */
                break;
            }
            c = 0;
        }
        if (!c) { *to++ = *p++; continue; }
        char buf[4];
        n = web_put_utf8(buf, c) - buf;
        if (n > q - p) n = q - p;
        memcpy(to, buf, n);
        to += n;
        p = q;
    }
    return (struct str){ out, to - out };
}

/* ---- the tree ---- */
struct node *web_new_node(struct web *w, struct node *parent, int tag) {
    w->nodes = web_grow(w, w->nodes, &w->node_room, w->node_count + 1, sizeof *w->nodes);
    struct node *e = web_alloc(w, sizeof *e);
    e->tag = tag;
    e->number = w->node_count;
    e->least = e->most = -1;
    w->nodes[w->node_count++] = e;
    e->parent = parent;
    if (parent) {
        e->depth = parent->depth + 1;
        if (parent->last) {
            parent->last->next = e;
            e->prev = parent->last;
            e->index = parent->last->index + (parent->last->tag != 0);
        } else parent->first = e;
        parent->last = e;
    }
    return e;
}

#define new_node web_new_node
static void add_text(struct web *w, struct node *parent, struct str s) {
    if (s.n) new_node(w, parent, 0)->text = s;
}

#define SET(...) ({ static const uint8_t set_[] = { __VA_ARGS__, 0 }; set_; })
static bool in(int tag, const uint8_t *set) { for (; *set; set++) if (*set == tag) return true; return false; }
_Static_assert(T_LAST < 256, "tags fit in a byte");

const uint8_t web_voids[] = { T_area, T_base, T_br, T_col, T_embed, T_hr, T_img, T_input, T_link, T_meta, T_param, T_source, T_track, T_wbr, T_frame, T_basefont, 0 };
const uint8_t web_raws[] = { T_script, T_style, T_template, T_math, T_object, T_canvas, T_noembed, T_iframe, T_noframes, T_svg, 0 };
static bool is_void(int t) { return in(t, web_voids); }
static bool is_raw(int t) { return in(t, web_raws); }
static bool ends_p(int t) {
    return in(t, SET(T_address, T_article, T_aside, T_blockquote, T_center, T_details, T_dialog, T_dir, T_div, T_dl, T_dd, T_dt, T_fieldset, T_figcaption, T_figure, T_footer,
                     T_form, T_h1, T_h2, T_h3, T_h4, T_h5, T_h6, T_header, T_hgroup, T_hr, T_li, T_main, T_menu, T_nav, T_ol, T_p, T_pre, T_search, T_section, T_summary, T_table, T_ul, T_xmp, T_listing));
}

/* What an opening tag closes: going outwards, an element of closes, but not beyond one of stops. */
static struct node *close_before(struct node *at, int tag) {
    const uint8_t *closes = NULL, *stops = SET(T_table);
    switch (tag) {
    case T_li: closes = SET(T_li); stops = SET(T_ul, T_ol, T_menu, T_dir, T_table); break;
    case T_dt: case T_dd: closes = SET(T_dt, T_dd); stops = SET(T_dl, T_table); break;
    case T_option: closes = SET(T_option); stops = SET(T_select); break;
    case T_optgroup: closes = SET(T_option, T_optgroup); stops = SET(T_select); break;
    case T_td: case T_th: closes = SET(T_td, T_th); break;
    case T_tr: closes = SET(T_td, T_th, T_tr); break;
    case T_tbody: case T_thead: case T_tfoot: case T_caption: closes = SET(T_td, T_th, T_tr, T_tbody, T_thead, T_tfoot, T_caption); break;
    case T_a:                                   /* links aren't inside each other */
        for (struct node *e = at; e->parent; e = e->parent) {
            if (e->tag == T_a) return e->parent;
            if (e->tag == T_td || e->tag == T_th || e->tag == T_table) break;
        }
        return at;
    }
    if (closes) {
        struct node *to = at;
        for (struct node *e = at; e->parent; e = e->parent) {
            if (in(e->tag, stops)) break;
            if (in(e->tag, closes)) to = e->parent;
        }
        return to;
    }
    if (ends_p(tag))
        for (struct node *e = at; e->parent && !in(e->tag, SET(T_button, T_td, T_th, T_table, T_li, T_div, T_section, T_article, T_figure)); e = e->parent)
            if (e->tag == T_p) return e->parent;
    return at;
}

/* Finds "</name", in small or capital letters; the end if it isn't there. */
static const char *find_end(const char *p, const char *end, const struct str *name) {
    while ((p = memchr(p, '<', end - p))) {
        if (end - p >= name->n + 2 && p[1] == '/') {
            int i = 0;
            while (i < name->n && lower(p[2 + i]) == name->p[i]) i++;
            if (i == name->n) return p;
        }
        p++;
    }
    return end;
}

static const char *find(const char *p, const char *end, const char *what) {
    int n = strlen(what);
    for (; (p = memchr(p, *what, end - p)); p++) {
        if (end - p < n) return NULL;
        if (!memcmp(p, what, n)) return p;
    }
    return NULL;
}

enum { MAX_ATTRS = 60 };
static const char *read_attributes(struct web *w, const char *p, const char *end, struct attr *attrs, int *count, bool *closed) {
    *count = 0;
    *closed = false;
    for (;;) {
        while (p < end && (space(*p) || *p == '/')) { *closed = *p == '/'; p++; }
        if (p >= end) return end;
        if (*p == '>') return p + 1;
        *closed = false;
        const char *name = p++;
        while (p < end && !space(*p) && *p != '=' && *p != '>' && *p != '/') p++;
        struct str key = { name, p - name }, value = { "", 0 };
        while (p < end && space(*p)) p++;
        if (p < end && *p == '=') {
            p++;
            while (p < end && space(*p)) p++;
            if (p < end && (*p == '"' || *p == '\'')) {
                const char *close = memchr(p + 1, *p, end - p - 1);
                if (!close) close = end;
                value = (struct str){ p + 1, close - p - 1 };
                p = close < end ? close + 1 : end;
            } else {
                const char *from = p;
                while (p < end && !space(*p) && *p != '>') p++;
                value = (struct str){ from, p - from };
            }
        }
        if (key.n > 40 || *count >= MAX_ATTRS) continue;
        char low[40];
        for (int i = 0; i < key.n; i++) low[i] = lower(key.p[i]);
        int number = attribute_name(w, low, key.n);
        bool there = false;
        for (int i = 0; i < *count; i++) there |= attrs[i].name == number;
        if (!there) attrs[(*count)++] = (struct attr){ number, web_unescape(w, value, true) };
    }
}

static struct attr *keep(struct web *w, struct attr *attrs, int count) {
    struct attr *out = count ? web_alloc(w, count * sizeof *out) : NULL;
    for (int i = 0; i < count; i++) {           /* style sheets look for these: rules about any other are left out */
        const char *p = attrs[i].value.p, *end = p + attrs[i].value.n;
        if (attrs[i].name == A_id && end > p) web_name(w, p, end - p);
        while (attrs[i].name == A_class && p < end) {
            while (p < end && space(*p)) p++;
            const char *from = p;
            while (p < end && !space(*p)) p++;
            if (p > from) web_name(w, from, p - from);
        }
    }
    if (count) memcpy(out, attrs, count * sizeof *out);
    return out;
}

static bool lazy(const struct node *e) { return web_attr(e, A_data_src) || web_attr(e, A_data_original) || web_attr(e, A_data_srcset) || web_attr(e, A_data_lazy_src); }

/* Pictures that JavaScript would load are often there twice, the second time in a <noscript>, with
 * its real address. That one takes the place of the <noscript>, and the other isn't shown. */
static void drop_doubles(struct web *w) {
    for (int i = 0; i < w->node_count; i++) {
        struct node *e = w->nodes[i], *img = e->first;
        if (e->tag != T_noscript || !e->parent) continue;
        while (img && !img->tag) img = img->next;
        if (!img || (img->tag != T_img && img->tag != T_picture)) continue;
        struct node *before = NULL, *after = e->next;
        for (struct node *c = e->parent->first; c != e; c = c->next) if (c->tag) before = c;
        while (after && !after->tag) after = after->next;
        for (int k = 0; k < 2; k++) {
            struct node *other = k ? after : before, *o = other;
            if (o && o->tag == T_picture) for (o = o->first; o && o->tag != T_img; o = o->next) { }
            if (!o || o->tag != T_img || !lazy(o)) continue;
            other->tag = T_template;
            for (struct node *c = e->first; c; c = c->next) if (c != img) { c->tag = 0; c->text.n = 0; }
            e->tag = img->tag;
            e->attrs = img->attrs;
            e->attr_count = img->attr_count;
            e->first = img->first;
            e->last = img->last;
            for (struct node *c = e->first; c; c = c->next) c->parent = e;
            img->tag = 0;
            img->first = img->last = NULL;
            break;
        }
    }
}

struct sheet *web_add_sheet(struct web *w, int at) {
    w->sheets = web_grow(w, w->sheets, &w->sheet_room, w->sheet_count + 1, sizeof *w->sheets);
    memmove(w->sheets + at + 1, w->sheets + at, (w->sheet_count - at) * sizeof *w->sheets);
    w->sheet_count++;
    for (int i = 0; i < w->sheet_count; i++) if (i != at && w->sheets[i].from >= at) w->sheets[i].from++;
    w->sheets[at] = (struct sheet){ .from = -1, .id = ++w->sheet_ids };
    return &w->sheets[at];
}

static bool has_word(struct str s, const char *word) {
    while (s.n) {
        int n = 0;
        while (n < s.n && !space(s.p[n])) n++;
        if (n && web_is((struct str){ s.p, n }, word)) return true;
        if (n < s.n) n++;
        s.p += n;
        s.n -= n;
    }
    return false;
}

/* Reads into body. deepest: how far the tree may go down below it. */
static void parse(struct web *w, struct node *body, const char *data, int size, int deepest) {
    bool whole = body == w->body, begun = !whole;       /* begun: we are in the body, not in the head */
    struct node *root = w->root, *at = body, *form = NULL;
    const char *p = data, *end = data + size;
    struct attr attrs[MAX_ATTRS];
    int count, hidden = 0;                      /* hidden: how many elements deeper than allowed we are */
    bool closed;
    while (p < end) {
        web_tick(w);
        if (w->node_count >= MAX_NODES || w->used > MAX_WEB / 2) { w->cut = true; break; }
        const char *lt = memchr(p, '<', end - p);
        if (!lt) lt = end;
        const char *text = p;
        while (lt < end && !(lt + 1 < end && (letter(lt[1]) || lt[1] == '/' || lt[1] == '!' || lt[1] == '?'))) {
            lt = lt + 1 < end ? memchr(lt + 1, '<', end - lt - 1) : NULL;       /* just the character */
            if (!lt) lt = end;
        }
        if (lt > text) {
            struct str s = { text, lt - text };
            if (!begun && web_trim(s).n) begun = true;
            if (begun || !w->scripting) add_text(w, at, web_unescape(w, s, false));
        }
        if (lt >= end) break;
        p = lt + 1;
        if (*p == '!' || *p == '?') {
            bool comment = end - p >= 3 && p[1] == '-' && p[2] == '-';
            const char *to = comment ? (end - p > 3 && p[3] == '>' ? p + 3 : find(p + 3, end, "-->")) : memchr(p, '>', end - p);
            if (w->scripting && comment && to && *to == '-') {      /* some scripts look for them */
                struct node *e = new_node(w, begun ? at : w->head, 0);
                e->kind = N_COMMENT;
                e->note = (struct str){ p + 3, to - p - 3 };
            }
            p = !to ? end : to + (comment && *to == '-' ? 3 : 1);
            continue;
        }
        bool closing = *p == '/';
        if (closing && (++p >= end || !letter(*p))) {
            const char *to = memchr(p, '>', end - p);
            p = to ? to + 1 : end;
            continue;
        }
        const char *name = p;
        char low[32];
        int n = 0;
        for (; p < end && !space(*p) && *p != '>' && *p != '/'; p++) if (n < 32) low[n++] = lower(*p);
        if (p >= end) break;                    /* cut off */
        int tag = p - name > 32 ? T_span : web_name(w, low, n);
        if (tag > 0xFFFF) tag = T_span;
        bool part = in(tag < 256 ? tag : 0, SET(T_tbody, T_thead, T_tfoot, T_tr, T_td, T_th, T_caption));
        if (closing) {
            const char *to = memchr(p, '>', end - p);
            p = to ? to + 1 : end;
            if (tag == T_form) form = NULL;
            if (tag == T_body || tag == T_html) continue;
            if (tag == T_br) { new_node(w, at, T_br); continue; }
            if (hidden && part) continue;
            if (hidden && !is_void(tag)) { hidden--; continue; }
            struct node *e = at;
            bool table = in(tag < 256 ? tag : 0, SET(T_table, T_tr, T_tbody, T_thead, T_tfoot));
            while (e != body && e->tag != tag && (table || !in(e->tag < 256 ? e->tag : 0, SET(T_td, T_th, T_table)))) e = e->parent;
            if (e != body && e->tag == tag) at = e->parent;
            else if (tag == T_p) new_node(w, at, T_p);
            continue;
        }
        p = read_attributes(w, p, end, attrs, &count, &closed);
        if (p >= end && end[-1] != '>') break;  /* cut off */
        if (tag == T_html || tag == T_body) {
            struct node *e = tag == T_html ? root : body;
            begun |= tag == T_body;
            if (whole && !e->attr_count) { e->attrs = keep(w, attrs, count); e->attr_count = count; }
            continue;
        }
        if (tag == T_head) { if (whole && w->head && !w->head->attr_count) { w->head->attrs = keep(w, attrs, count); w->head->attr_count = count; } continue; }
        if (hidden && part) continue;           /* of a table that is too deep: only its text stays */
        struct node found = { .attrs = attrs, .attr_count = count }, *kept = NULL;
        bool meta = in(tag < 256 ? tag : 0, SET(T_base, T_meta, T_link, T_title, T_style, T_script, T_noscript, T_template));
        begun |= !meta;
        if (w->scripting && meta) {             /* scripts want to see these, too */
            kept = new_node(w, begun ? at : w->head, tag);
            kept->attrs = keep(w, attrs, count);
            kept->attr_count = count;
            kept->started = !whole;
        }
        if (tag == T_base) { if (!w->base.n && whole) w->base = web_get(&found, A_href); continue; }
        if (tag == T_meta) {
            if (whole && web_is(web_get(&found, A_http_equiv), "refresh")) w->refresh = web_get(&found, A_content);
            continue;
        }
        if (tag == T_link) {
            struct str rel = web_get(&found, A_rel);
            if (!whole) kept->fresh = true;     /* its style sheet begins when it is put on the page: see web_sync() */
            else if (has_word(rel, "stylesheet") && !has_word(rel, "alternate") && !web_attr(&found, A_disabled) && web_trim(web_get(&found, A_href)).n && w->sheet_count < 200) {
                struct sheet *s = web_add_sheet(w, w->sheet_count);
                s->external = true;
                s->href = web_trim(web_get(&found, A_href));
                s->media = web_get(&found, A_media);
                if (kept) { s->node = kept; kept->sheet = s->id; }
            }
            continue;
        }
        if ((tag == T_noscript && w->scripting) || tag == T_title || tag == T_textarea || tag == T_xmp || (tag < 256 && is_raw(tag))) {
            struct str inside = { p, 0 };
            if (!(closed && (tag == T_svg || tag == T_math))) {
                const char *to = find_end(p, end, &(struct str){ low, n });
                inside.n = to - p;
                to = to < end ? memchr(to, '>', end - to) : NULL;
                p = to ? to + 1 : end;
            }
            if (tag == T_title) {
                struct str title = web_unescape(w, web_trim(inside), false);
                if (!w->title.n && whole) w->title = title;
                if (kept) add_text(w, kept, title);
            } else if (tag == T_template) {
                if (kept) kept->note = inside;
            } else if (tag == T_script || tag == T_noscript) {
                if (kept) add_text(w, kept, inside);
            } else if (tag == T_style) {
                if (kept) add_text(w, kept, inside);
                if (!whole) kept->fresh = true;
                else if (w->sheet_count < 200) {
                    struct sheet *s = web_add_sheet(w, w->sheet_count);
                    s->data = inside;
                    s->there = true;
                    s->media = web_get(&found, A_media);
                    if (kept) { s->node = kept; kept->sheet = s->id; }
                }
            } else if (tag == T_textarea || tag == T_xmp || tag == T_svg || tag == T_iframe || (w->scripting && (tag == T_canvas || tag == T_object))) {
                at = tag == T_xmp ? close_before(at, tag) : at;
                struct node *e = new_node(w, at, tag);
                e->attrs = keep(w, attrs, count);
                e->attr_count = count;
                e->form = form;
                if (tag == T_svg) e->text = (struct str){ lt, inside.p + inside.n - lt };
                else if (tag == T_textarea || tag == T_xmp) add_text(w, e, tag == T_textarea ? web_unescape(w, inside, false) : inside);
            }
            continue;
        }
        if (tag < 256) at = close_before(at, tag);
        while (at->depth < body->depth) at = body;
        struct node *e = new_node(w, at, tag);
        e->attrs = keep(w, attrs, count);
        e->attr_count = count;
        if (tag == T_form) form = e;
        e->form = form;
        e->on = web_attr(e, A_checked) || (tag == T_option && web_attr(e, A_selected));
        if (tag < 256 && is_void(tag)) continue;
        if (at->depth - body->depth < deepest || (part && at->depth - body->depth < deepest + 4)) at = e;      /* a table goes on to its cells: nothing else in it shows */
        else hidden++;                          /* what is in it goes to the one around it */
    }
}

void web_parse(struct web *w, const char *data, int size) {
    web_name(w, "html", 4);
    w->root = web_new_node(w, NULL, T_html);
    if (w->scripting) w->head = web_new_node(w, w->root, T_head);
    w->body = web_new_node(w, w->root, T_body);
    parse(w, w->body, data, size, MAX_DEPTH - 1);
    if (!w->scripting) drop_doubles(w);         /* else a script puts the pictures there */
    web_order(w);
}

struct node *web_parse_part(struct web *w, const char *data, int size, int depth) {
    struct node *e = web_make(w, T_template, N_FRAGMENT);
    parse(w, e, data, size, depth > MAX_DEPTH - 2 ? 2 : MAX_DEPTH - depth);
    for (int i = e->number; i < w->node_count; i++) w->nodes[i]->fresh = true;
    return e;
}
