/* What scripts may do to the tree of a page. Nothing is ever freed before the page is closed: a node that was
 * taken out can be put back, and no number a script knows ever means another node. After changes web_sync()
 * brings all that depends on them up to date. */
#include <string.h>
#include "web.h"

static bool same(struct str a, struct str b) { return a.n == b.n && (a.p == b.p || !memcmp(a.p, b.p, a.n)); }
static bool in(int tag, const uint8_t *set) { if (tag > 255) return false; for (; *set; set++) if (*set == tag) return true; return false; }
static struct str copy(struct web *w, struct str s) {
    char *to = web_alloc(w, s.n + 1);
    memcpy(to, s.p, s.n);
    return (struct str){ to, s.n };
}

struct node *web_make(struct web *w, int tag, int kind) {
    struct node *e = web_new_node(w, NULL, tag);
    e->kind = kind;
    e->fresh = true;
    return e;
}

bool web_on_page(const struct web *w, const struct node *e) {
    while (e->parent) e = e->parent;
    return e == w->root;
}

void web_touch(struct web *w, struct node *e) {
    w->dirty = true;
    for (; e; e = e->parent) e->fresh = true;
}

static int depth_of(const struct node *e) { int n = 0; while ((e = e->parent)) n++; return n; }
static int height_of(const struct node *top) {
    int most = 0, now = 0;
    for (const struct node *e = top;;) {
        if (e->first) { e = e->first; if (++now > most) most = now; continue; }
        while (e != top && !e->next) { e = e->parent; now--; }
        if (e == top) return most;
        e = e->next;
    }
}

static void unlink_node(struct node *e) {
    struct node *p = e->parent;
    if (!p) return;
    if (e->prev) e->prev->next = e->next; else p->first = e->next;
    if (e->next) e->next->prev = e->prev; else p->last = e->prev;
    e->parent = e->prev = e->next = NULL;
}
void web_cut(struct web *w, struct node *e) {
    if (!e->parent || e->parent == w->root) {   /* the page always has a head and a body */
        if (e == w->root || e == w->head || e == w->body) return;
        if (!e->parent) return;
    }
    web_touch(w, e->parent);
    unlink_node(e);
}

const char *web_put(struct web *w, struct node *parent, struct node *child, struct node *before) {
    if ((!parent->tag && parent->kind != N_FRAGMENT) || child == w->root || child == w->body || child == w->head) return "it can't be put there";
    for (const struct node *up = parent; up; up = up->parent) if (up == child) return "it can't be put into itself";
    if (before == child) before = child->next;
    if (before && before->parent != parent) return "the node to put it before isn't there";
    if (depth_of(parent) + 1 + height_of(child) > MAX_DEPTH + 6) return "too many elements in each other";
    struct node *next = child->kind == N_FRAGMENT ? child->first : child;
    while (next) {
        struct node *e = next;
        next = child->kind == N_FRAGMENT ? e->next : NULL;
        if (e->parent) { web_touch(w, e->parent); unlink_node(e); }
        e->parent = parent;
        e->next = before;
        e->prev = before ? before->prev : parent->last;
        if (e->prev) e->prev->next = e; else parent->first = e;
        if (before) before->prev = e; else parent->last = e;
    }
    web_touch(w, parent);
    return NULL;
}

void web_set(struct web *w, struct node *e, int name, const struct str *value) {
    int i = 0;
    while (i < e->attr_count && e->attrs[i].name != name) i++;
    if (!value) {
        if (i == e->attr_count) return;
        struct attr *less = e->attr_count > 1 ? web_alloc(w, (e->attr_count - 1) * sizeof *less) : NULL;     /* others may have the old ones, too */
        for (int k = 0, n = 0; k < e->attr_count; k++) if (k != i) less[n++] = e->attrs[k];
        e->attrs = less;
        e->attr_room = --e->attr_count;
    } else {
        if (i < e->attr_count && same(e->attrs[i].value, *value)) return;
        struct str own = copy(w, *value);
        if (i == e->attr_count) {
            if (i >= 200) return;
            if (!e->attr_room) e->attr_room = e->attr_count;
            e->attrs = web_grow(w, e->attrs, &e->attr_room, i + 1, sizeof *e->attrs);
            e->attrs[e->attr_count++].name = name;
        }
        e->attrs[i].value = own;
        const char *p = own.p, *end = p + own.n;        /* style sheets look for these */
        if (name == A_id && own.n) web_name(w, p, own.n);
        while (name == A_class && p < end) {
            while (p < end && (uint8_t)*p <= ' ') p++;
            const char *from = p;
            while (p < end && (uint8_t)*p > ' ') p++;
            if (p > from) web_name(w, from, p - from);
        }
    }
    if (name == A_checked || (name == A_selected && e->tag == T_option)) e->on = value != NULL;
    web_touch(w, e);
}

void web_set_text(struct web *w, struct node *e, struct str s) {
    struct str *to = e->kind == N_COMMENT ? &e->note : &e->text;
    if (e->tag || same(*to, s)) return;
    *to = copy(w, s);
    if (e->kind != N_COMMENT) web_touch(w, e);
}

struct node *web_copy(struct web *w, const struct node *from, bool deep) {
    struct node *top = NULL, *to = NULL;
    for (const struct node *e = from;;) {
        web_tick(w);
        struct node *c = web_make(w, e->tag, e->kind);
        c->text = e->text;
        c->note = e->note;
        c->on = e->on;
        c->started = e->started;
        c->attr_count = c->attr_room = e->attr_count;
        if (e->attr_count) c->attrs = memcpy(web_alloc(w, e->attr_count * sizeof *c->attrs), e->attrs, e->attr_count * sizeof *c->attrs);
        if (!top) top = to = c;
        else {
            c->parent = to;
            c->prev = to->last;
            if (to->last) to->last->next = c; else to->first = c;
            to->last = c;
        }
        if (!deep) return top;
        if (e->first) { e = e->first; to = c; continue; }
        while (e != from && !e->next) { e = e->parent; to = to->parent; }
        if (e == from) return top;
        e = e->next;
    }
}

/* ---- as HTML, in arena 3 ---- */
struct out { struct web *w; char *p; int n, room; };
static void put(struct out *o, const char *p, int n) {
    if (o->n + n > MAX_WEB / 4) n = 0;
    o->p = web_grow(o->w, o->p, &o->room, o->n + n + 1, 1);
    memcpy(o->p + o->n, p, n);
    o->n += n;
}
#define PUT(o, s) put(o, s, sizeof s - 1)
static void put_escaped(struct out *o, struct str s, bool attribute) {
    const char *from = s.p, *end = s.p + s.n;
    for (const char *p = from; p < end; p++) {
        if (*p != '&' && (attribute ? *p != '"' : *p != '<' && *p != '>')) continue;
        put(o, from, p - from);
        from = p + 1;
        if (*p == '&') PUT(o, "&amp;");
        else if (*p == '"') PUT(o, "&quot;");
        else if (*p == '<') PUT(o, "&lt;");
        else PUT(o, "&gt;");
    }
    put(o, from, end - from);
}
static void put_node(struct out *o, const struct node *e, bool open) {
    if (!e->tag) {
        if (!open) return;
        if (e->kind == N_COMMENT) { PUT(o, "<!--"); put(o, e->note.p, e->note.n); PUT(o, "-->"); return; }
        const struct node *p = e->parent;
        if (p && (p->tag == T_script || p->tag == T_style || p->tag == T_noscript || p->tag == T_xmp)) put(o, e->text.p, e->text.n);
        else put_escaped(o, e->text, false);
        return;
    }
    if (e->kind == N_FRAGMENT) return;
    if (e->tag == T_svg && !e->first && e->text.n) { if (open) put(o, e->text.p, e->text.n); return; }
    struct str name = o->w->names[e->tag].s;
    if (open) {
        PUT(o, "<");
        put(o, name.p, name.n);
        for (int i = 0; i < e->attr_count; i++) {
            struct str a = o->w->names[e->attrs[i].name].s;
            PUT(o, " ");
            put(o, a.p, a.n);
            PUT(o, "=\"");
            put_escaped(o, e->attrs[i].value, true);
            PUT(o, "\"");
        }
        PUT(o, ">");
        if (e->tag == T_template) put(o, e->note.p, e->note.n);
    } else if (!in(e->tag, web_voids)) {
        PUT(o, "</");
        put(o, name.p, name.n);
        PUT(o, ">");
    }
}
struct str web_html(struct web *w, const struct node *top, bool outer) {
    struct out o = { .w = w };
    w->arena = 3;
    if (!outer && top->tag == T_template && top->kind == N_NORMAL) put(&o, top->note.p, top->note.n);
    else if (!outer && top->tag == T_svg && !top->first) {
        const char *end = top->text.p + top->text.n, *from = top->text.n ? memchr(top->text.p, '>', top->text.n) : NULL, *to = end;
        while (from && to > from && *to != '<') to--;
        if (from && to > from) put(&o, from + 1, to - from - 1);
    } else for (const struct node *e = top;;) {
        web_tick(w);
        if (e != top || outer) put_node(&o, e, true);
        if (e->first) { e = e->first; continue; }
        if (e != top || outer) put_node(&o, e, false);
        while (e != top && !e->next) { e = e->parent; if (e != top || outer) put_node(&o, e, false); }
        if (e == top) break;
        e = e->next;
    }
    w->arena = 0;
    return (struct str){ o.p ? o.p : "", o.n };
}

/* ---- after changes ---- */
struct sheet *web_sheet(struct web *w, int id) {
    for (int i = 0; id && i < w->sheet_count; i++) if (w->sheets[i].id == id) return &w->sheets[i];
    return NULL;
}

int web_url(struct web *w, struct str s) {
    s = web_trim(s);
    if (!s.n) return 0;
    for (int i = 1; i < w->url_count; i++) if (same(w->urls[i].address, s)) return i;
    if (w->url_count >= 5000) return 0;
    if (!w->url_count) w->url_count = 1;
    w->urls = web_grow(w, w->urls, &w->url_room, w->url_count + 1, sizeof *w->urls);
    w->urls[w->url_count] = (struct url){ .address = copy(w, s) };      /* it may come from the styles, which don't stay */
    return w->url_count++;
}

static void look_at_sheet(struct web *w, struct node *e) {
    struct sheet *s = web_sheet(w, e->sheet);
    struct str rel = web_get(e, A_rel), href = web_trim(web_get(e, A_href));
    if (e->tag == T_link) {
        bool is = false;
        for (int i = 0; i + 10 <= rel.n; i++) is |= web_is((struct str){ rel.p + i, 10 }, "stylesheet");
        if (!is || !href.n || web_attr(e, A_disabled)) { if (s) s->off = true; e->sheet = is && s ? e->sheet : 0; return; }
    }
    bool new = !s;
    if (new) {
        if (w->sheet_count >= 200) return;
        s = web_add_sheet(w, w->sheet_count);
        s->node = e;
        e->sheet = s->id;
    }
    s->media = web_get(e, A_media);
    if (e->tag == T_link) {
        if (new || !same(s->href, href)) { s->external = true; s->there = false; s->data = (struct str){ "", 0 }; s->href = href; }
        return;
    }
    int size = 0;
    for (const struct node *c = e->first; c; c = c->next) if (!c->tag) size += c->text.n + 1;
    char *to = web_alloc(w, size + 1);
    size = 0;
    for (const struct node *c = e->first; c; c = c->next) if (!c->tag) { memcpy(to + size, c->text.p, c->text.n); size += c->text.n; to[size++] = '\n'; }
    s->data = (struct str){ to, size };
    s->there = true;
    if (new) web_find_imports(w, s - w->sheets);
}

static void put_in_order(struct web *w, struct node *e) {
    w->order = web_grow(w, w->order, &w->order_room, w->order_count + 1, sizeof *w->order);
    e->at = w->order_count;
    e->round = w->round;
    w->order[w->order_count++] = e;
    if (e->parent) {
        e->depth = e->parent->depth + 1;
        e->index = e->prev ? e->prev->index + (e->prev->tag != 0) : 0;
    }
}
void web_order(struct web *w) {
    w->round++;
    w->order_count = 0;
    if (!w->scripting) {                        /* they came in this order, and stay so */
        w->order = w->nodes;
        w->order_count = w->node_count;
        w->order_room = 0;
        for (int i = 0; i < w->node_count; i++) { w->nodes[i]->at = i; w->nodes[i]->round = w->round; }
        return;
    }
    int onclick = web_find_name(w, "onclick", 7);
    for (struct node *e = w->root; e;) {
        put_in_order(w, e);
        if (onclick && !e->clicks) e->clicks = e != w->body && web_attr(e, onclick);
        if (e->first) { e = e->first; continue; }
        while (e && !e->next) e = e->parent;
        if (e) e = e->next;
    }
}

void web_sync(struct web *w) {
    if (!w->dirty) return;
    web_order(w);
    w->dirty = false;
    for (int i = 0; i < w->order_count; i++) {
        struct node *e = w->order[i];
        if (!e->fresh) continue;
        if (e->tag == T_input || e->tag == T_select || e->tag == T_textarea || e->tag == T_button) {
            struct node *up = e->parent;
            while (up && up->tag != T_form) up = up->parent;
            if (up) e->form = up;
        } else if (e->tag == T_img) e->url = web_url(w, web_picture_address(e));
        else if (e->tag == T_style || e->tag == T_link) look_at_sheet(w, e);
        else if (e->tag == T_svg && e->first) { struct str s = web_html(w, e, true); e->text = copy(w, s); web_rewind(w); }
        else if (e->tag == T_title) for (const struct node *c = e->first; c; c = c->next) if (!c->tag && c->text.n) w->title = c->text;
        e->fresh = false;
    }
    for (int i = 0; i < w->sheet_count; i++) {
        struct sheet *s = &w->sheets[i];
        if (s->node) s->off = s->node->round != w->round || (s->node->tag == T_link && (web_attr(s->node, A_disabled) || !web_attr(s->node, A_href)));
    }
}
