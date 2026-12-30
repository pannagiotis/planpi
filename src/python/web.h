/* Pages from the web: webhtml.c reads HTML into a tree, webcss.c finds out how each element
 * looks, weblayout.c gives everything its place in pixels, modweb.c is the Python module.
 * Everything here comes from strangers: every size is limited, and all memory belongs to one
 * struct web, which ends with the page. */
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "font.h"

enum { MAX_DEPTH = 90, MAX_NODES = 80000, MAX_ITEMS = 120000, FAR = 4000000, MAX_WEB = 28 << 20,
       MAX_INNER = 8 << 20, MAX_INNERS = 14 << 20 };      /* bytes for a page inside of another, and for all of them */

/* ---- names: numbers for tags, attributes, classes and ids ---- */
#define TAGS(X) X(html) X(head) X(body) X(a) X(abbr) X(address) X(article) X(aside) X(audio) X(b) X(base) X(basefont) X(big) X(blockquote) X(br) X(button) \
    X(canvas) X(caption) X(center) X(cite) X(code) X(col) X(colgroup) X(dd) X(del) X(details) X(dfn) X(dialog) X(dir) X(div) X(dl) X(dt) X(em) X(embed) \
    X(fieldset) X(figcaption) X(figure) X(font) X(footer) X(form) X(frame) X(h1) X(h2) X(h3) X(h4) X(h5) X(h6) X(header) X(hgroup) X(hr) X(i) X(iframe) \
    X(img) X(input) X(ins) X(kbd) X(label) X(legend) X(li) X(link) X(listing) X(main) X(map) X(mark) X(math) X(menu) X(meta) X(nav) X(nobr) X(noembed) \
    X(noframes) X(noscript) X(object) X(ol) X(optgroup) X(option) X(p) X(param) X(picture) X(pre) X(q) X(s) X(samp) X(script) X(search) X(section) X(select) \
    X(small) X(source) X(span) X(strike) X(strong) X(style) X(sub) X(summary) X(sup) X(svg) X(table) X(tbody) X(td) X(template) X(textarea) X(tfoot) X(th) \
    X(thead) X(time) X(title) X(tr) X(track) X(tt) X(u) X(ul) X(var) X(video) X(wbr) X(xmp) X(area)
#define ATTRIBUTES(X) X(class) X(id) X(href) X(src) X(srcset) X(alt) X(name) X(width) X(height) X(type) X(value) X(action) X(method) X(checked) X(selected) \
    X(disabled) X(size) X(cols) X(rows) X(colspan) X(rowspan) X(align) X(valign) X(start) X(content) X(hidden) X(open) X(rel) X(media) X(bgcolor) X(color) \
    X(border) X(cellpadding) X(cellspacing) X(placeholder) X(poster) X(formaction) X(face) X(background) X(text) X(sizes) X(charset) X(nowrap) X(reversed) \
    X(maxlength) X(role)
enum {
    T_NONE,
#define X(n) T_##n,
    TAGS(X)
    T_LAST,
#undef X
#define X(n) A_##n,
    A_BEFORE = T_LAST - 1, ATTRIBUTES(X)
#undef X
    A_data_src, A_data_original, A_data_srcset, A_data_lazy_src, A_http_equiv, NAMES_FIXED
};

struct str { const char *p; int n; };
struct attr { int name; struct str value; };
struct style;
struct node {
    struct node *parent, *first, *last, *next, *prev;
    uint16_t tag, attr_count;                   /* tag 0: text */
    uint8_t depth;
    bool on, touched;                           /* checkbox: its state; touched: the user changed it */
    uint8_t picture;                            /* 0: not known, 1: size known, 2: there is none */
    uint8_t kind;                               /* N_NORMAL, or a comment (its tag is 0, too) or a fragment (the root of a few loose nodes) */
    bool fresh, started, clicks, boxed;         /* what depends on it has to be looked at again; a script that has run, or never may; scripts want to know of clicks */
    int number, index;                          /* in web.nodes, for as long as the page is there; among the elements of its parent */
    int at, round;                              /* its place in web.order, if round is web.round: then it is on the page */
    int sheet;                                  /* of <style> and <link>: the id of its style sheet, or 0 */
    struct str text;                            /* of text; of an svg: all of it */
    struct str note;                            /* of a comment; of a template: what is in it */
    struct attr *attrs;
    int attr_room;                              /* 0: as many as there are */
    struct node *form;
    struct style *style;                        /* NULL: it isn't shown */
    struct node *extra[2];                      /* ::before, ::after */
    int least, most;                            /* widths, once measured; -1: not yet */
    int url;                                    /* of a picture: its number in web.urls, or 0 */
    int pic_w, pic_h;
    int box[4];                                 /* where it is on the page: x, y, width, height; only known with scripts */
};
enum { N_NORMAL, N_COMMENT, N_FRAGMENT };

struct sheet {                                  /* a style sheet, in the order they count */
    int id;
    struct str data, href, media;
    int from;                                   /* the sheet that imported it, or -1 */
    bool there, external, off;                  /* off: its element isn't on the page any more */
    struct node *node;                          /* that element, with scripts */
};

/* ---- how something looks ---- */
enum { L_AUTO, L_SET, L_FIT, L_MIN, L_MAX };    /* a length: from the contents, px + pct %, as wide as the contents ... */
struct len { float px, pct; uint8_t kind; };
enum { D_INLINE, D_NONE, D_BLOCK, D_INLINE_BLOCK, D_FLEX, D_INLINE_FLEX, D_GRID, D_INLINE_GRID, D_TABLE, D_INLINE_TABLE, D_ROW, D_ROW_GROUP, D_CELL, D_CAPTION,
       D_COLUMN, D_ITEM, D_CONTENTS, D_FLOW_ROOT };
enum { P_STATIC, P_RELATIVE, P_ABSOLUTE, P_FIXED };
enum { AL_START, AL_CENTER, AL_END, AL_STRETCH, AL_BASELINE, AL_BETWEEN, AL_AROUND, AL_EVENLY, AL_AUTO };
enum { VA_BASE, VA_MIDDLE, VA_TOP, VA_BOTTOM, VA_SUB, VA_SUPER };
enum { WS_NORMAL, WS_NOWRAP, WS_PRE, WS_PRE_WRAP, WS_PRE_LINE };
enum { LIST_DISC, LIST_CIRCLE, LIST_SQUARE, LIST_NONE, LIST_DECIMAL, LIST_ALPHA, LIST_UPPER_ALPHA, LIST_ROMAN, LIST_UPPER_ROMAN };
enum { CASE_NONE, CASE_UPPER, CASE_LOWER, CASE_FIRST };
enum { FIT_FILL, FIT_COVER, FIT_CONTAIN, FIT_AUTO };
enum { TRACK_AUTO, TRACK_LEN, TRACK_FR, TRACK_MIN, TRACK_MAX };
struct track { uint8_t kind; float fr; struct len len, least; };
struct tracks { int count, fill; struct track t[]; };       /* fill: the one that repeats as often as there is room, or -1 */
struct area { struct str name; int r0, c0, r1, c1; };
struct areas { int count, rows, columns; struct area a[]; };
struct line { int16_t at; int16_t span; struct str name; };    /* at 0: anywhere; span 0: not said */
struct variable { struct str name, value; struct variable *next; };
struct scope { struct scope *outer; struct variable *slots[32]; };

struct style {
    /* what the elements inside have too */
    uint32_t made_by;                           /* of ::before and ::after: see style_node */
    uint32_t fill;                              /* of an svg; 0: not said */
    uint32_t color, back;                       /* back: the color behind it, whoever painted it */
    float size, line;                           /* letters in pixels; line height: times the size if not over_px, 0: normal */
    bool line_px, bold, italic, underline, strike, invisible, over;    /* over: there may be a picture behind it */
    uint8_t family, align, white, caps, list, collapse;
    float indent, spacing;                      /* spacing: between the cells of a table */
    struct scope *vars;
    /* what they haven't */
    uint8_t display, position, side, clear, clip, border_box, valign, fit, has_back, paint;     /* side: float, 1 left, 2 right; clip: overflow, 1 hidden, 2 scrolls */
    uint32_t paint_color;
    struct str image;                           /* the address of the background */
    uint8_t image_fit, image_x, image_y, image_repeat;      /* x and y in %, and: */
    float image_px, image_py;
    struct len image_w, image_h;
    struct len width, height, min_w, max_w, min_h, max_h, margin[4], padding[4], inset[4], basis, gap_x, gap_y;
    uint16_t border[4];
    uint8_t border_style[4];
    uint32_t border_color[4];
    uint8_t column, reverse, wrap, justify, items, self, justify_items, justify_self, flow_column, radius;
    float grow, shrink, ratio, shift_x, shift_y, shift_x_pct, shift_y_pct;
    int order, lines;                           /* lines: line-clamp */
    struct tracks *columns, *rows, *auto_rows;
    struct areas *areas;
    struct line place[4];                       /* row start, column start, row end, column end */
    struct str content;
    bool has_content, ellipsis, under;          /* under: z-index is negative */
};
enum { TOP, RIGHT, BOTTOM, LEFT };

/* ---- what is seen ---- */
enum { I_FILL, I_TEXT, I_PICTURE, I_FIELD, I_SVG, I_AREA, I_BOX, I_FRAME, I_GONE };      /* I_FRAME: the place of another page, see frames() in modweb.c; I_AREA: not seen, but a click there is one on the node; I_BOX: only tells where a box is */
struct item {
    uint8_t kind, font;
    uint16_t size;                              /* of the letters, in tenths of a pixel; of an area: how round its corners are; of a picture: 1 for a background */
    int url;
    int x, y, w, h;                             /* y of text: its baseline */
    int full_w, full_h, off_x, off_y;           /* of a picture: how large it is, and which part of it is seen */
    uint32_t color;
    struct str text;                            /* or the address of a picture */
    struct node *node;
};

struct fonts { struct font f[12]; int count; uint16_t advance[12][0x530]; };   /* sans serif mono, each: plain bold italic both */

struct web {
    struct arena { struct block *blocks; char *at, *end; } arenas[4];     /* memory: of the page, of its styles, of its layout, of one question */
    int arena;
    size_t used;
    bool inner;                                 /* a page inside of another: it gets less */
    void *owner;
    int work;
    uint32_t looked;
    struct { struct str s; } *names;
    int *name_slots;
    int name_count, name_room, slot_count;
    struct node **nodes;                        /* all there have been, by their number */
    int node_count, node_room;
    struct node **order;                        /* those on the page, in its order; without scripts these are the same */
    int order_count, order_room, round;
    struct node *root, *body, *head;
    bool scripting, dirty;                      /* whether scripts may change it, and whether they have since web_sync(); styles and layout are old then */
    void *js;                                   /* see webjs.c */
    struct rules *asking;                       /* for web_select() */
    bool cut, plain, no_pictures;
    struct url { struct str address; uint8_t state; int w, h; bool loose; } *urls;     /* pictures; state: 0 not known, 1 there, 2 failed */
    int url_count, url_room;
    struct str title, base, refresh;
    struct sheet *sheets;
    int sheet_count, sheet_room, sheet_ids;
    int width, height;                          /* of the window */
    struct rules *rules;
    struct fonts *fonts;
    struct item *items;
    int item_count, item_room;
    int total;                                  /* the height of the page */
    struct pending *pending;
    int pending_count, pending_room;
    int extras, styles;                         /* how many there are, to see where the memory goes */
    int again;                                  /* how many boxes around are being laid out for the second time */
    int most_steps;                             /* see webcss.c */
};

void *web_alloc(struct web *w, size_t size);    /* full of zeros; raises MemoryError */
void web_tick(struct web *w);                   /* now and then: may raise, if the user wants to stop */
void web_stack(void);                           /* raises if there is too little left of the stack */
void web_free(struct web *w);
void *web_grow(struct web *w, void *old, int *room, int count, size_t size);

int web_name(struct web *w, const char *p, int n);          /* its number, a new one if need be */
int web_find_name(struct web *w, const char *p, int n);     /* 0: nothing on the page has it */
const struct str *web_attr(const struct node *e, int name);
struct str web_get(const struct node *e, int name);         /* an empty one if it isn't there */
bool web_is(struct str s, const char *word);                /* small and capital letters are the same */
int web_int(struct str s, int otherwise);
struct str web_trim(struct str s);
struct str web_unescape(struct web *w, struct str s, bool attribute);
char *web_put_utf8(char *to, uint32_t c);
uint32_t web_utf8(const char **p, const char *end);         /* the next character; never beyond end */

void web_parse(struct web *w, const char *data, int size);
struct node *web_parse_part(struct web *w, const char *data, int size, int depth);     /* a fragment, for a place so deep in the page */
struct sheet *web_add_sheet(struct web *w, int at);
int web_find_imports(struct web *w, int number);            /* how many were put before it */
void web_style(struct web *w);
bool web_condition(struct web *w, struct str media);
uint32_t web_mix(uint32_t over, uint32_t under);            /* colors with their opacity in the highest byte */
bool web_color(struct str s, uint32_t *out);
float web_text_width(struct web *w, const char *p, const char *end, int font, int size);
void web_layout(struct web *w);
struct str web_picture_address(const struct node *e);
bool web_sized(struct web *w, struct node *e);              /* whether its size doesn't depend on the picture itself */
void web_picture_box(struct web *w, struct node *e, int *width, int *height);
struct node *web_option(const struct node *e, int *count);  /* the chosen one of a select */
int web_attribute_name(struct web *w, const char *p, int n);

/* ---- what scripts change: webdom.c ---- */
struct node *web_make(struct web *w, int tag, int kind);    /* a loose node */
const char *web_put(struct web *w, struct node *parent, struct node *child, struct node *before);     /* NULL, or what is wrong; before: NULL for the end */
void web_cut(struct web *w, struct node *e);                /* takes it out of the tree; it can be put back */
void web_set(struct web *w, struct node *e, int name, const struct str *value);      /* an attribute; NULL removes it */
void web_set_text(struct web *w, struct node *e, struct str s);
void web_touch(struct web *w, struct node *e);              /* something about it has changed */
struct str web_html(struct web *w, const struct node *e, bool outer);
struct node *web_copy(struct web *w, const struct node *e, bool deep);
bool web_on_page(const struct web *w, const struct node *e);
void web_sync(struct web *w);                               /* after changes: order, forms, style sheets, pictures */
void web_order(struct web *w);
int web_url(struct web *w, struct str s);                   /* the number of a picture's address; 0: there is none */
struct sheet *web_sheet(struct web *w, int id);
void web_rewind(struct web *w);                             /* forgets arena 3 */
int web_select(struct web *w, struct str s, struct node *root, struct node *only, struct node **out, int most);  /* those in root that a selector fits, or whether only does; -1: it makes no sense */
struct str web_look(struct web *w, const struct node *e, struct str name, char *buf, int size);       /* a CSS property as it is now */
struct node *web_new_node(struct web *w, struct node *parent, int tag);
extern const uint8_t web_voids[], web_raws[];
