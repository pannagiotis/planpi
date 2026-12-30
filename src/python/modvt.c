/* The _vt module: what a terminal such as xterm makes of the text and codes that programs on other computers
 * send (/lib/terminals.py shows it). Nothing that comes in can do more than change the cells here. */
#include "py/runtime.h"
#include "py/objstr.h"
#include "py/unicode.h"
#include "port.h"

/* Colors: 0: the usual one, NUMBERED | 0..255, or EXACT | 0xRRGGBB */
#define NUMBERED 0x1000000u
#define EXACT 0x2000000u
enum { BOLD = 1, DIM = 2, UNDERLINE = 4, REVERSE = 8, HIDDEN = 16, WIDE = 32, REST = 64 };     /* REST: the right half of a wide character */
struct cell { uint32_t code; uint32_t ink, paper; };         /* code: the character, and from bit 21 on how it looks */
#define CODE 0x1FFFFF
#define LOOKS(c) ((c)->code >> 21)
struct row { int cols; struct cell cells[]; };
struct pen { uint32_t looks, ink, paper; };
struct saved { int x, y; struct pen pen; bool origin; uint8_t set, sets[2]; };
#define MOST_COLS 400
#define MOST_ROWS 200
#define PARAMS 16
enum state { TEXT, ESCAPE, CHARSET, HASH, CSI, IGNORE, STRING, STRING_ESCAPE };

struct screen {
    mp_obj_base_t base;
    int cols, rows, x, y, top, bottom;          /* top, bottom: the rows that scroll; bottom isn't one of them */
    struct row **now, **other;                  /* the rows shown; those of the other page: for vim, and what was there before */
    struct row **past;                          /* a ring of rows that have gone */
    int past_cap, past_count, past_at;
    uint32_t gone;                              /* rows that have ever gone up */
    struct pen pen;
    struct saved saved, saved_main;
    bool at_other, wrap_next, origin, wraps, inserts, visible, newline;
    bool app_cursor, app_keypad, brackets;
    uint8_t set, sets[2];                       /* 1: lines and corners instead of small letters */
    uint8_t *tabs;
    uint32_t last;                              /* for REP */
    enum state state;
    char kind;                                  /* of a CSI: ? > = or 0 */
    char between;
    int params[PARAMS], count;
    bool sub[PARAMS];                           /* came after a colon */
    uint32_t code; int more; uint32_t least;    /* UTF-8 in progress */
    char string[256]; int string_size; char string_kind;
    char title[200];
    vstr_t answer;
    uint32_t bells;
};

static int clamp(int v, int low, int high) { return v < low ? low : v > high ? high : v; }

static void blank(const struct screen *s, struct row *r, int from, int to) {
    for (int i = from < 0 ? 0 : from; i < to && i < r->cols; i++) r->cells[i] = (struct cell){ ' ', 0, s->pen.paper };
}
static struct row *new_row(int cols) {
    struct row *r = m_malloc(sizeof *r + cols * sizeof(struct cell));
    r->cols = cols;
    for (int i = 0; i < cols; i++) r->cells[i] = (struct cell){ ' ', 0, 0 };
    return r;
}

static void put_back(struct screen *s) { s->wrap_next = false; }

/* Half of a wide character can't stay alone. */
static void mend(struct row *r, int x) {
    if (x > 0 && x < r->cols && LOOKS(&r->cells[x]) & REST) r->cells[x - 1].code = ' ', r->cells[x].code = ' ';
}

/* The first rows of the part go n up; new ones come at its end. */
static void scroll_up(struct screen *s, int top, int bottom, int n) {
    n = clamp(n, 0, bottom - top);
    for (; n > 0; n--) {
        struct row *r = s->now[top], *old = NULL;
        if (!top && !s->at_other && s->past_cap) {      /* it can still be looked at */
            struct row *next = new_row(s->cols);        /* first, as this may fail */
            old = s->past[s->past_at];
            s->past[s->past_at] = r;
            s->past_at = (s->past_at + 1) % s->past_cap;
            if (s->past_count < s->past_cap) s->past_count++;
            s->gone++;
            if (old) m_free(old);
            r = next;
        }
        memmove(s->now + top, s->now + top + 1, (bottom - top - 1) * sizeof *s->now);
        s->now[bottom - 1] = r;
        blank(s, r, 0, s->cols);
    }
}
static void scroll_down(struct screen *s, int top, int bottom, int n) {
    for (n = clamp(n, 0, bottom - top); n > 0; n--) {
        struct row *r = s->now[bottom - 1];
        memmove(s->now + top + 1, s->now + top, (bottom - top - 1) * sizeof *s->now);
        s->now[top] = r;
        blank(s, r, 0, s->cols);
    }
}

static void line_feed(struct screen *s) {
    if (s->y == s->bottom - 1) scroll_up(s, s->top, s->bottom, 1);
    else if (s->y < s->rows - 1) s->y++;
    put_back(s);
}

static int width_of(uint32_t c) {               /* as other systems count */
    if (c < 0x300) return c != 0xAD;
    if (c < 0x370 || (c >= 0x483 && c < 0x48A) || (c >= 0x591 && c < 0x5BE) || (c >= 0x610 && c < 0x61B) || (c >= 0x64B && c < 0x660) || (c >= 0x200B && c < 0x2010)
        || (c >= 0x202A && c < 0x202F) || (c >= 0x2060 && c < 0x2070) || (c >= 0x20D0 && c < 0x2100) || (c >= 0xFE00 && c < 0xFE10) || (c >= 0xFE20 && c < 0xFE30) || c == 0xFEFF
        || (c >= 0xE0000 && c < 0xE0200)) return 0;
    if ((c >= 0x1100 && c < 0x1160) || (c >= 0x2E80 && c < 0x303F) || (c >= 0x3041 && c < 0xA4D0) || (c >= 0xAC00 && c < 0xD7A4) || (c >= 0xF900 && c < 0xFB00)
        || (c >= 0xFE30 && c < 0xFE70) || (c >= 0xFF01 && c < 0xFF61) || (c >= 0xFFE0 && c < 0xFFE7) || (c >= 0x1F300 && c < 0x1F650) || (c >= 0x1F680 && c < 0x1F700)
        || (c >= 0x1F900 && c < 0x1FA00) || (c >= 0x20000 && c < 0x3FFFE)) return 2;
    return 1;
}

static void put(struct screen *s, uint32_t c) {
    static const uint16_t lines[] = {           /* from ` on, as a VT100 has them */
        0x25C6, 0x2592, 0x2409, 0x240C, 0x240D, 0x240A, 0xB0, 0xB1, 0x2424, 0x240B, 0x2518, 0x2510, 0x250C, 0x2514, 0x253C, 0x23BA,
        0x23BB, 0x2500, 0x23BC, 0x23BD, 0x251C, 0x2524, 0x2534, 0x252C, 0x2502, 0x2264, 0x2265, 0x3C0, 0x2260, 0xA3, 0xB7 };
    if (s->sets[s->set] && c >= '`' && c <= '~') c = lines[c - '`'];
    int wide = width_of(c);
    if (!wide || wide > s->cols) return;        /* the font can't put marks on letters */
    if (s->wrap_next && s->wraps) { s->x = 0; line_feed(s); }
    if (s->x + wide > s->cols) {
        if (s->wraps) { blank(s, s->now[s->y], s->x, s->cols); s->x = 0; line_feed(s); }
        else s->x = s->cols - wide;
    }
    struct row *r = s->now[s->y];
    mend(r, s->x);
    mend(r, s->x + wide);
    if (s->inserts) memmove(r->cells + s->x + wide, r->cells + s->x, (s->cols - s->x - wide) * sizeof *r->cells);
    r->cells[s->x] = (struct cell){ c | (s->pen.looks | (wide == 2 ? WIDE : 0)) << 21, s->pen.ink, s->pen.paper };
    if (wide == 2) r->cells[s->x + 1] = (struct cell){ ' ' | (s->pen.looks | REST) << 21, s->pen.ink, s->pen.paper };
    s->last = c;
    s->wrap_next = s->x + wide >= s->cols;
    s->x = s->wrap_next ? s->cols - 1 : s->x + wide;
}

static void go(struct screen *s, int x, int y) {        /* y: from the top of the part, if so chosen */
    if (s->origin) y = clamp(y + s->top, s->top, s->bottom - 1);
    s->x = clamp(x, 0, s->cols - 1);
    s->y = clamp(y, 0, s->rows - 1);
    put_back(s);
}

static void save(struct screen *s) { s->saved = (struct saved){ s->x, s->y, s->pen, s->origin, s->set, { s->sets[0], s->sets[1] } }; }
static void restore(struct screen *s) {
    const struct saved *v = &s->saved;
    s->pen = v->pen; s->origin = v->origin; s->set = v->set; s->sets[0] = v->sets[0]; s->sets[1] = v->sets[1];
    s->x = clamp(v->x, 0, s->cols - 1);
    s->y = clamp(v->y, 0, s->rows - 1);
    put_back(s);
}

static void swap(struct screen *s, bool other) {
    if (other == s->at_other) return;
    struct row **t = s->now; s->now = s->other; s->other = t;
    struct saved v = s->saved; s->saved = s->saved_main; s->saved_main = v;
    s->at_other = other;
}
static void clear(struct screen *s, int from, int to) { for (int y = from; y < to; y++) blank(s, s->now[y], 0, s->cols); }

static void usual(struct screen *s) {           /* as at the start */
    swap(s, false);
    s->pen = (struct pen){ 0, 0, 0 };
    s->top = 0; s->bottom = s->rows;
    s->x = s->y = 0;
    s->origin = s->inserts = s->newline = s->app_cursor = s->app_keypad = s->brackets = s->wrap_next = false;
    s->wraps = s->visible = true;
    s->set = s->sets[0] = s->sets[1] = 0;
    for (int i = 0; i < MOST_COLS; i++) s->tabs[i] = i % 8 == 0;
    save(s);
}

#define say(s, ...) do { if ((s)->answer.len < 1000) vstr_printf(&(s)->answer, __VA_ARGS__); } while (0)      /* or nobody reads them */

static void mode(struct screen *s, int n, bool on) {
    if (s->kind != '?') {
        if (n == 4) s->inserts = on;
        if (n == 20) s->newline = on;
        return;
    }
    switch (n) {
    case 1: s->app_cursor = on; break;
    case 6: s->origin = on; go(s, 0, 0); break;
    case 7: s->wraps = on; put_back(s); break;
    case 25: s->visible = on; break;
    case 47: case 1047:
        if (!on && s->at_other && n == 1047) clear(s, 0, s->rows);
        swap(s, on);
        put_back(s);
        break;
    case 1048: if (on) save(s); else restore(s); break;
    case 1049:
        if (on == s->at_other) break;
        if (on) { save(s); swap(s, true); clear(s, 0, s->rows); }
        else { swap(s, false); restore(s); }
        break;
    case 2004: s->brackets = on; break;
    }
}

static void looks(struct screen *s) {           /* CSI ... m */
    for (int i = 0; i < s->count; i++) {
        int n = s->params[i];
        if (n == 38 || n == 48) {
            uint32_t color = 0;
            bool ok = false;
            int next = i + 1, all = next;
            while (all < s->count && s->sub[all]) all++;        /* 38:2::1:2:3 */
            int how = next < s->count ? s->params[next] : 0;
            if (all > next) {
                if (how == 5 && all > next + 1) color = NUMBERED | (s->params[next + 1] & 255), ok = true;
                if (how == 2 && all >= next + 4) color = EXACT | (s->params[all - 3] & 255) << 16 | (s->params[all - 2] & 255) << 8 | (s->params[all - 1] & 255), ok = true;
                i = all - 1;
            } else if (how == 5 && next + 1 < s->count) {
                color = NUMBERED | (s->params[next + 1] & 255), ok = true;
                i += 2;
            } else if (how == 2 && next + 3 < s->count) {
                color = EXACT | (s->params[next + 1] & 255) << 16 | (s->params[next + 2] & 255) << 8 | (s->params[next + 3] & 255), ok = true;
                i += 4;
            } else return;
            if (ok) { if (n == 38) s->pen.ink = color; else s->pen.paper = color; }
            continue;
        }
        bool none = n == 4 && i + 1 < s->count && s->sub[i + 1] && !s->params[i + 1];
        while (i + 1 < s->count && s->sub[i + 1]) i++;         /* 4:3, a curly line */
        uint32_t *l = &s->pen.looks;
        if (n == 0) s->pen = (struct pen){ 0, 0, 0 };
        else if (n == 1) *l |= BOLD;
        else if (n == 2) *l |= DIM;
        else if (n == 4 || n == 21) *l = none ? *l & ~UNDERLINE : *l | UNDERLINE;
        else if (n == 7) *l |= REVERSE;
        else if (n == 8) *l |= HIDDEN;
        else if (n == 22) *l &= ~(BOLD | DIM);
        else if (n == 24) *l &= ~UNDERLINE;
        else if (n == 27) *l &= ~REVERSE;
        else if (n == 28) *l &= ~HIDDEN;
        else if (n >= 30 && n < 38) s->pen.ink = NUMBERED | (n - 30);
        else if (n == 39) s->pen.ink = 0;
        else if (n >= 40 && n < 48) s->pen.paper = NUMBERED | (n - 40);
        else if (n == 49) s->pen.paper = 0;
        else if (n >= 90 && n < 98) s->pen.ink = NUMBERED | (n - 90 + 8);
        else if (n >= 100 && n < 108) s->pen.paper = NUMBERED | (n - 100 + 8);
    }
}

static void erase(struct screen *s, int from, int to) {
    struct row *r = s->now[s->y];
    mend(r, from);
    mend(r, to);
    blank(s, r, from, to);
}

static void command(struct screen *s, char c) {
    int *p = s->params, n = p[0] ? p[0] : 1, m = s->count > 1 && p[1] ? p[1] : 1;
    struct row *r = s->now[s->y];
    if (!s->count) s->count = 1;
    if (s->between) {
        if (s->between == '!' && c == 'p') { bool other = s->at_other; usual(s); swap(s, other); }
        return;
    }
    if (s->kind == '>') { if (c == 'c') say(s, "\033[>0;10;0c"); return; }
    if (s->kind && s->kind != '?') return;
    if (s->kind == '?' && !strchr("hlJKn", c)) return;
    switch (c) {
    case 'A': { int least = s->y >= s->top ? s->top : 0; s->y = clamp(s->y - n, least, s->rows - 1); put_back(s); break; }
    case 'B': case 'e': { int most = s->y < s->bottom ? s->bottom - 1 : s->rows - 1; s->y = clamp(s->y + n, 0, most); put_back(s); break; }
    case 'C': case 'a': s->x = clamp(s->x + n, 0, s->cols - 1); put_back(s); break;
    case 'D': s->x = clamp(s->x - n, 0, s->cols - 1); put_back(s); break;
    case 'E': s->y = clamp(s->y + n, 0, s->y < s->bottom ? s->bottom - 1 : s->rows - 1); s->x = 0; put_back(s); break;
    case 'F': s->y = clamp(s->y - n, s->y >= s->top ? s->top : 0, s->rows - 1); s->x = 0; put_back(s); break;
    case 'G': case '`': s->x = clamp(n - 1, 0, s->cols - 1); put_back(s); break;
    case 'd': go(s, s->x, n - 1); break;
    case 'H': case 'f': go(s, m - 1, n - 1); break;
    case 'I': for (; n > 0 && s->x < s->cols - 1; n--) do s->x++; while (s->x < s->cols - 1 && !s->tabs[s->x]); put_back(s); break;
    case 'Z': for (; n > 0 && s->x > 0; n--) do s->x--; while (s->x > 0 && !s->tabs[s->x]); put_back(s); break;
    case 'J':
        if (p[0] == 0) { erase(s, s->x, s->cols); clear(s, s->y + 1, s->rows); }
        else if (p[0] == 1) { clear(s, 0, s->y); erase(s, 0, s->x + 1); }
        else if (p[0] == 2) clear(s, 0, s->rows);
        else if (p[0] == 3) {
            for (int i = 0; i < s->past_cap; i++) s->past[i] = NULL;
            s->past_count = s->past_at = 0;
        }
        put_back(s);
        break;
    case 'K': erase(s, p[0] ? 0 : s->x, p[0] == 1 ? s->x + 1 : s->cols); put_back(s); break;
    case 'X': erase(s, s->x, n > s->cols - s->x ? s->cols : s->x + n); put_back(s); break;
    case '@':
        n = clamp(n, 0, s->cols - s->x);
        mend(r, s->x);
        memmove(r->cells + s->x + n, r->cells + s->x, (s->cols - s->x - n) * sizeof *r->cells);
        blank(s, r, s->x, s->x + n);
        put_back(s);
        break;
    case 'P':
        n = clamp(n, 0, s->cols - s->x);
        mend(r, s->x);
        mend(r, s->x + n);
        memmove(r->cells + s->x, r->cells + s->x + n, (s->cols - s->x - n) * sizeof *r->cells);
        blank(s, r, s->cols - n, s->cols);
        put_back(s);
        break;
    case 'L': if (s->y >= s->top && s->y < s->bottom) { scroll_down(s, s->y, s->bottom, n); s->x = 0; put_back(s); } break;
    case 'M':
        if (s->y >= s->top && s->y < s->bottom) {
            bool other = s->at_other;
            s->at_other = true;                 /* what is deleted hasn't gone up */
            scroll_up(s, s->y, s->bottom, n);
            s->at_other = other;
            s->x = 0;
            put_back(s);
        }
        break;
    case 'S': scroll_up(s, s->top, s->bottom, n); break;
    case 'T': if (s->count < 2) scroll_down(s, s->top, s->bottom, n); break;
    case 'b': if (s->last) for (n = clamp(n, 0, s->cols * s->rows); n > 0; n--) put(s, s->last); break;
    case 'c': if (!p[0]) say(s, "\033[?62;22c"); break;
    case 'g': if (p[0] == 3) memset(s->tabs, 0, MOST_COLS); else if (!p[0]) s->tabs[s->x] = 0; break;
    case 'h': case 'l': for (int i = 0; i < s->count; i++) mode(s, p[i], c == 'h'); break;
    case 'm': looks(s); break;
    case 'n':
        if (p[0] == 5 && !s->kind) say(s, "\033[0n");
        if (p[0] == 6) say(s, s->kind ? "\033[?%d;%dR" : "\033[%d;%dR", s->y + 1 - (s->origin ? s->top : 0), s->x + 1);
        break;
    case 'r': {
        int top = n - 1, bottom = s->count > 1 && p[1] ? p[1] : s->rows;
        if (bottom > s->rows) bottom = s->rows;
        if (top < bottom - 1) { s->top = top; s->bottom = bottom; go(s, 0, 0); }
        break;
    }
    case 's': save(s); break;
    case 'u': restore(s); break;
    case 't': if (p[0] == 18) say(s, "\033[8;%d;%dt", s->rows, s->cols); break;
    }
}

static void escape(struct screen *s, char c) {
    s->state = TEXT;
    switch (c) {
    case '[':
        s->state = CSI;
        s->count = 0;
        s->kind = s->between = 0;
        memset(s->params, 0, sizeof s->params);
        memset(s->sub, 0, sizeof s->sub);
        break;
    case ']': case 'P': case '_': case '^': case 'X': s->state = STRING; s->string_size = 0; s->string_kind = c; break;
    case '(': case ')': s->state = CHARSET; s->kind = c; break;
    case '*': case '+': case '-': case '.': case '/': case '%': case ' ': case '#': s->state = HASH; s->kind = c; break;
    case '7': save(s); break;
    case '8': restore(s); break;
    case 'D': line_feed(s); break;
    case 'E': s->x = 0; line_feed(s); break;
    case 'H': s->tabs[s->x] = 1; break;
    case 'M': if (s->y == s->top) scroll_down(s, s->top, s->bottom, 1); else if (s->y > 0) s->y--; put_back(s); break;
    case 'c': usual(s); clear(s, 0, s->rows); break;
    case '=': s->app_keypad = true; break;
    case '>': s->app_keypad = false; break;
    }
}

static void string_done(struct screen *s) {
    s->state = TEXT;
    s->string[s->string_size] = 0;
    if (s->string_kind != ']' || (s->string[0] != '0' && s->string[0] != '2') || s->string[1] != ';') return;
    size_t n = 0;
    for (const char *t = s->string + 2; *t && n < sizeof s->title - 1; t++) if ((uint8_t)*t >= ' ' && *t != 127) s->title[n++] = *t;
    s->title[n] = 0;
}

static void control(struct screen *s, uint8_t c) {
    switch (c) {
    case 7: s->bells++; break;
    case 8: if (s->x) s->x--; put_back(s); break;
    case 9: do { if (s->x < s->cols - 1) s->x++; } while (s->x < s->cols - 1 && !s->tabs[s->x]); break;
    case 10: case 11: case 12: line_feed(s); if (s->newline) s->x = 0; break;
    case 13: s->x = 0; put_back(s); break;
    case 14: s->set = 1; break;
    case 15: s->set = 0; break;
    case 24: case 26: s->state = TEXT; break;
    case 27: s->state = ESCAPE; break;
    }
}

static void take(struct screen *s, uint8_t c) {
    if (s->state == STRING || s->state == STRING_ESCAPE) {
        if (s->state == STRING_ESCAPE) {
            string_done(s);
            if (c != '\\') escape(s, c);
        } else if (c == 27) s->state = STRING_ESCAPE;
        else if (c == 7) string_done(s);
        else if (c == 24 || c == 26) s->state = TEXT;
        else if (s->string_size < (int)sizeof s->string - 1) s->string[s->string_size++] = c;
        return;
    }
    if (s->more) {                              /* the rest of a character */
        if ((c & 0xC0) == 0x80) {
            s->code = s->code << 6 | (c & 63);
            if (--s->more) return;
            put(s, s->code < s->least || s->code > 0x10FFFF || (s->code >= 0xD800 && s->code < 0xE000) || (s->code >= 0x80 && s->code < 0xA0) ? 0xFFFD : s->code);
            return;
        }
        s->more = 0;
        put(s, 0xFFFD);
    }
    if (c < 32) { control(s, c); return; }
    switch (s->state) {
    case TEXT:
        if (c < 127) put(s, c);
        else if (c >= 0xC2 && c < 0xF5) {
            s->more = c < 0xE0 ? 1 : c < 0xF0 ? 2 : 3;
            s->code = c & (0x3F >> s->more);
            s->least = c < 0xE0 ? 0x80 : c < 0xF0 ? 0x800 : 0x10000;
        } else if (c != 127) put(s, 0xFFFD);
        break;
    case ESCAPE: escape(s, c); break;
    case CHARSET: s->sets[s->kind == ')'] = c == '0'; s->state = TEXT; break;
    case HASH:
        if (s->kind == '#' && c == '8') for (int y = 0; y < s->rows; y++) for (int x = 0; x < s->cols; x++) s->now[y]->cells[x] = (struct cell){ 'E', 0, 0 };
        s->state = TEXT;
        break;
    case CSI:
        if (c >= '0' && c <= '9') {
            if (!s->count) s->count = 1;
            int *p = &s->params[s->count - 1];
            if (*p < 100000) *p = *p * 10 + c - '0';
        } else if (c == ';' || c == ':') {
            if (!s->count) s->count = 1;
            if (s->count == PARAMS) { s->state = IGNORE; break; }
            s->sub[s->count++] = c == ':';
        } else if (c >= '<' && c <= '?') { if (s->count || s->kind) s->state = IGNORE; else s->kind = c; }
        else if (c < 0x30) s->between = c;
        else { s->state = TEXT; if (c >= 0x40 && c < 127) command(s, c); }
        break;
    case IGNORE: if (c >= 0x40) s->state = TEXT; break;
    default: s->state = TEXT;
    }
}

/* ---- for Python ---- */
static struct row **new_rows(int cols, int rows) {
    struct row **r = m_new0(struct row *, rows);
    for (int i = 0; i < rows; i++) r[i] = new_row(cols);
    return r;
}

/* Screen(columns, rows, past=0): past: how many rows that have gone up can still be looked at */
static mp_obj_t screen_make_new(const mp_obj_type_t *type, size_t n, size_t n_kw, const mp_obj_t *a) {
    mp_arg_check_num(n, n_kw, 2, 3, false);
    int cols = clamp(mp_obj_get_int(a[0]), 2, MOST_COLS), rows = clamp(mp_obj_get_int(a[1]), 2, MOST_ROWS), past = n > 2 ? clamp(mp_obj_get_int(a[2]), 0, 10000) : 0;
    struct screen *s = mp_obj_malloc(struct screen, type);
    memset((char *)s + sizeof s->base, 0, sizeof *s - sizeof s->base);
    s->cols = cols;
    s->rows = rows;
    s->now = new_rows(cols, rows);
    s->other = new_rows(cols, rows);
    if (past) s->past = m_new0(struct row *, past);
    s->past_cap = past;
    s->tabs = m_new0(uint8_t, MOST_COLS);
    vstr_init(&s->answer, 32);
    usual(s);
    s->saved_main = s->saved;
    return MP_OBJ_FROM_PTR(s);
}

static mp_obj_t screen_feed(mp_obj_t self, mp_obj_t data) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(data, &b, MP_BUFFER_READ);
    for (size_t i = 0; i < b.len; i++) take(MP_OBJ_TO_PTR(self), ((const uint8_t *)b.buf)[i]);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(screen_feed_obj, screen_feed);

/* Rows of another width. What is cut off is gone, as in xterm. */
static struct row *fitted(const struct row *old, int cols) {
    struct row *r = new_row(cols);
    int n = old->cols < cols ? old->cols : cols;
    memcpy(r->cells, old->cells, n * sizeof *r->cells);
    if (n < old->cols && LOOKS(&r->cells[n - 1]) & WIDE) r->cells[n - 1].code = ' ';
    return r;
}

static mp_obj_t screen_resize(mp_obj_t self, mp_obj_t cols_in, mp_obj_t rows_in) {
    struct screen *s = MP_OBJ_TO_PTR(self);
    int cols = clamp(mp_obj_get_int(cols_in), 2, MOST_COLS), rows = clamp(mp_obj_get_int(rows_in), 2, MOST_ROWS);
    if (cols == s->cols && rows == s->rows) return mp_const_none;
    bool other = s->at_other;
    int main_y = other ? s->saved_main.y : s->y, gone = main_y >= rows ? main_y - rows + 1 : 0;       /* the cursor's row stays */
    struct row **lists[2] = { s->now, s->other };
    struct row **made[2] = { m_new0(struct row *, rows), m_new0(struct row *, rows) };
    for (int k = 0; k < 2; k++) {
        bool is_main = (k == 0) != other;
        int skip = is_main ? gone : 0;
        for (int y = 0; y < rows; y++) made[k][y] = y + skip < s->rows ? fitted(lists[k][y + skip], cols) : new_row(cols);
    }
    struct row **main_rows = lists[other ? 1 : 0];      /* only now, as making rows may fail */
    for (int y = 0; y < gone && s->past_cap; y++) {
        s->past[s->past_at] = main_rows[y];
        s->past_at = (s->past_at + 1) % s->past_cap;
        if (s->past_count < s->past_cap) s->past_count++;
        s->gone++;
    }
    s->now = made[0];
    s->other = made[1];
    s->cols = cols;
    s->rows = rows;
    if (other) s->saved_main.y -= gone; else { s->y -= gone; s->saved.y -= gone; }
    s->x = clamp(s->x, 0, cols - 1);
    s->y = clamp(s->y, 0, rows - 1);
    s->top = 0;
    s->bottom = rows;
    s->wrap_next = false;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_3(screen_resize_obj, screen_resize);

/* The row number y, where 0 is the oldest one that is kept; NULL: there is none */
static const struct row *row_at(const struct screen *s, int y) {
    int past = s->at_other ? 0 : s->past_count;
    if (y < 0 || y >= past + s->rows) return NULL;
    if (y >= past) return s->now[y - past];
    return s->past[(s->past_at - s->past_count + y + s->past_cap) % s->past_cap];
}

static const uint32_t sixteen[16] = { 0x1C1F24, 0xD0433B, 0x3FA34D, 0xC99A2E, 0x3E74D8, 0xA855C2, 0x2E9DA6, 0xC9CED6, 0x6B7380, 0xFF6B61, 0x64D974, 0xF2CB55, 0x72A3FF, 0xD884F0, 0x5CD6DE, 0xFFFFFF };
#define INK 0xD8DCE2
#define PAPER 0x101418

static uint32_t color_of(uint32_t c, uint32_t none) {
    if (c & EXACT) return c & 0xFFFFFF;
    if (!(c & NUMBERED)) return none;
    c &= 255;
    if (c < 16) return sixteen[c];
    if (c >= 232) return (8 + (c - 232) * 10) * 0x10101;
    c -= 16;
#define LEVEL(v) ((v) ? 55 + (v) * 40 : 0)
    return LEVEL(c / 36) << 16 | LEVEL(c / 6 % 6) << 8 | LEVEL(c % 6);
}

static void colors_of(const struct cell *c, uint32_t *ink, uint32_t *paper) {
    uint32_t l = LOOKS(c), i = c->ink;
    if (l & BOLD && i & NUMBERED && (i & 255) < 8) i += 8;
    *ink = color_of(i, INK);
    *paper = color_of(c->paper, PAPER);
    if (l & DIM) *ink = ((*ink >> 1) & 0x7F7F7F) + ((*paper >> 1) & 0x7F7F7F);
    if (l & REVERSE) { uint32_t t = *ink; *ink = *paper; *paper = t; }
    if (l & HIDDEN) *ink = *paper;
}

static void run(vstr_t *v, int row, int from, int to, const char *what, uint32_t color) {
    if (v->len) vstr_add_str(v, ", ");
    if (what) vstr_printf(v, "%d %d %d %s", row, from, to, what);
    else vstr_printf(v, "%d %d %d #%06x", row, from, to, (unsigned)color);
}

/* page(first[, y1, x1, y2, x2, color]): the rows from first on, for a page in a window: text, inks, shades, styles.
 * What is between the two places is marked. */
static mp_obj_t screen_page(size_t n, const mp_obj_t *a) {
    struct screen *s = MP_OBJ_TO_PTR(a[0]);
    int first = mp_obj_get_int(a[1]), y1 = -1, x1 = 0, y2 = -1, x2 = 0;
    uint32_t mark = 0;
    if (n > 6) y1 = mp_obj_get_int(a[2]), x1 = mp_obj_get_int(a[3]), y2 = mp_obj_get_int(a[4]), x2 = mp_obj_get_int(a[5]), mark = mp_obj_get_int_truncated(a[6]);
    vstr_t text, parts[3];
    vstr_init(&text, s->cols * s->rows);
    for (int i = 0; i < 3; i++) vstr_init(&parts[i], 256);
    for (int r = 0; r < s->rows; r++) {
        const struct row *row = row_at(s, first + r);
        if (r) vstr_add_char(&text, '\n');
        if (!row) continue;
        int cols = row->cols < s->cols ? row->cols : s->cols, end = cols;
        while (end && (row->cells[end - 1].code & CODE) == ' ') end--;
        for (int x = 0; x < end; x++) vstr_add_char(&text, row->cells[x].code & CODE);
        int from[3] = { 0, 0, 0 };
        uint32_t was[3] = { INK, PAPER, 0 };
        for (int x = 0; x <= s->cols; x++) {
            uint32_t is[3] = { INK, PAPER, 0 };
            if (x < cols) {
                colors_of(&row->cells[x], &is[0], &is[1]);
                is[2] = LOOKS(&row->cells[x]) & (BOLD | UNDERLINE);
                if ((row->cells[x].code & CODE) == ' ' && !(is[2] & UNDERLINE)) is[0] = was[0], is[2] = was[2] & UNDERLINE ? 0 : was[2];
            }
            int y = first + r;
            if (x < s->cols && y1 >= 0 && (y > y1 || (y == y1 && x >= x1)) && (y < y2 || (y == y2 && x < x2))) is[1] = mark;
            for (int k = 0; k < 3; k++) {
                if (x < s->cols && is[k] == was[k]) continue;
                if (k == 2 && was[2]) run(&parts[2], r, from[2], x, was[2] == BOLD ? "bold" : was[2] == UNDERLINE ? "underline" : "bold+underline", 0);
                if (k < 2 && was[k] != (k ? PAPER : INK)) run(&parts[k], r, from[k], x, NULL, was[k]);
                from[k] = x;
                was[k] = is[k];
            }
        }
    }
    mp_obj_t out[4] = { mp_obj_new_str_from_vstr(&text) };
    for (int i = 0; i < 3; i++) out[i + 1] = mp_obj_new_str_from_vstr(&parts[i]);
    return mp_obj_new_tuple(4, out);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(screen_page_obj, 2, 7, screen_page);

/* The nearest of the text screen's 16 colors, which are in another order. */
static int nearest(uint32_t c, uint32_t rgb) {
    static const uint8_t order[16] = { 0, 4, 2, 6, 1, 5, 3, 7, 8, 12, 10, 14, 9, 13, 11, 15 };
    static const uint32_t vga[16] = { 0, 0x0000AA, 0x00AA00, 0x00AAAA, 0xAA0000, 0xAA00AA, 0xAA5500, 0xAAAAAA, 0x555555, 0x5555FF, 0x55FF55, 0x55FFFF, 0xFF5555, 0xFF55FF, 0xFFFF55, 0xFFFFFF };
    if (c & NUMBERED && (c & 255) < 16) return order[c & 15];
    int best = 0, least = 1 << 30;
    for (int i = 0; i < 16; i++) {
        int r = (int)(rgb >> 16 & 255) - (int)(vga[i] >> 16), g = (int)(rgb >> 8 & 255) - (int)(vga[i] >> 8 & 255), b = (int)(rgb & 255) - (int)(vga[i] & 255);
        int far = r * r * 2 + g * g * 4 + b * b;
        if (far < least) best = i, least = far;
    }
    return best;
}

/* row(y): for the text console: a list of (text, color, background), with colors from 0 to 15 */
static mp_obj_t screen_row(mp_obj_t self, mp_obj_t y_in) {
    struct screen *s = MP_OBJ_TO_PTR(self);
    const struct row *row = row_at(s, mp_obj_get_int(y_in));
    mp_obj_t list = mp_obj_new_list(0, NULL);
    vstr_t v;
    vstr_init(&v, s->cols + 4);
    int was = -1;
    for (int x = 0; x <= s->cols; x++) {
        int is = 7;
        if (x < s->cols && row && x < row->cols) {
            const struct cell *c = &row->cells[x];
            uint32_t l = LOOKS(c), ink, paper;
            colors_of(c, &ink, &paper);
            int a = c->ink ? nearest(c->ink, color_of(c->ink, INK)) : 7, b = c->paper ? nearest(c->paper, color_of(c->paper, PAPER)) : 0;
            if (l & BOLD && a < 8) a += 8;
            if (l & DIM && a == 7) a = 8;
            if (l & REVERSE) { int t = a; a = b; b = t; }
            if (l & HIDDEN) a = b;
            is = a | b << 4;
        }
        if (x == s->cols || (is != was && was >= 0)) {
            mp_obj_t t[3] = { mp_obj_new_str(v.buf, v.len), MP_OBJ_NEW_SMALL_INT(was & 15), MP_OBJ_NEW_SMALL_INT(was >> 4) };
            mp_obj_list_append(list, mp_obj_new_tuple(3, t));
            v.len = 0;
        }
        was = is;
        if (x < s->cols) vstr_add_char(&v, row && x < row->cols ? row->cells[x].code & CODE : ' ');
    }
    return list;
}
static MP_DEFINE_CONST_FUN_OBJ_2(screen_row_obj, screen_row);

/* text(y1, x1, y2, x2): to copy it; without the empty ends of the rows */
static mp_obj_t screen_text(size_t n, const mp_obj_t *a) {
    (void)n;
    struct screen *s = MP_OBJ_TO_PTR(a[0]);
    int y1 = mp_obj_get_int(a[1]), x1 = mp_obj_get_int(a[2]), y2 = mp_obj_get_int(a[3]), x2 = mp_obj_get_int(a[4]);
    if (y1 < 0) y1 = x1 = 0;
    vstr_t v;
    vstr_init(&v, 256);
    for (int y = y1; y <= y2; y++) {
        const struct row *row = row_at(s, y);
        if (!row) break;
        int from = y == y1 && x1 > 0 ? x1 : 0, to = y == y2 && x2 < row->cols ? x2 : row->cols;
        while (to > from && (row->cells[to - 1].code & CODE) == ' ') to--;
        for (int x = from; x < to; x++) if (!(LOOKS(&row->cells[x]) & REST)) vstr_add_char(&v, row->cells[x].code & CODE);
        if (y < y2) vstr_add_char(&v, '\n');
    }
    return mp_obj_new_str_from_vstr(&v);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(screen_text_obj, 5, 5, screen_text);

/* answer(): what the terminal says to the program, such as where the cursor is; only once */
static mp_obj_t screen_answer(mp_obj_t self) {
    struct screen *s = MP_OBJ_TO_PTR(self);
    mp_obj_t r = mp_obj_new_bytes((uint8_t *)s->answer.buf, s->answer.len);
    s->answer.len = 0;
    return r;
}
static MP_DEFINE_CONST_FUN_OBJ_1(screen_answer_obj, screen_answer);

static void screen_attr(mp_obj_t self, qstr name, mp_obj_t *to) {
    struct screen *s = MP_OBJ_TO_PTR(self);
    if (to[0] != MP_OBJ_NULL) return;           /* only for reading */
    switch (name) {
    case MP_QSTR_columns: to[0] = MP_OBJ_NEW_SMALL_INT(s->cols); break;
    case MP_QSTR_rows: to[0] = MP_OBJ_NEW_SMALL_INT(s->rows); break;
    case MP_QSTR_x: to[0] = MP_OBJ_NEW_SMALL_INT(s->x); break;
    case MP_QSTR_y: to[0] = MP_OBJ_NEW_SMALL_INT(s->y); break;
    case MP_QSTR_past: to[0] = MP_OBJ_NEW_SMALL_INT(s->at_other ? 0 : s->past_count); break;
    case MP_QSTR_gone: to[0] = mp_obj_new_int_from_uint(s->gone); break;
    case MP_QSTR_bells: to[0] = mp_obj_new_int_from_uint(s->bells); break;
    case MP_QSTR_visible: to[0] = mp_obj_new_bool(s->visible); break;
    case MP_QSTR_other: to[0] = mp_obj_new_bool(s->at_other); break;
    case MP_QSTR_app_cursor: to[0] = mp_obj_new_bool(s->app_cursor); break;
    case MP_QSTR_brackets: to[0] = mp_obj_new_bool(s->brackets); break;
    case MP_QSTR_title: {
        size_t n = strlen(s->title);
        to[0] = unicode_encoding_check(MP_ENCODING_UTF8, (const byte *)s->title, n) ? mp_obj_new_str(s->title, n) : MP_OBJ_NEW_QSTR(MP_QSTR_);
        break;
    }
    default: to[1] = MP_OBJ_SENTINEL;
    }
}

static const mp_rom_map_elem_t screen_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_feed), MP_ROM_PTR(&screen_feed_obj) },
    { MP_ROM_QSTR(MP_QSTR_resize), MP_ROM_PTR(&screen_resize_obj) },
    { MP_ROM_QSTR(MP_QSTR_page), MP_ROM_PTR(&screen_page_obj) },
    { MP_ROM_QSTR(MP_QSTR_row), MP_ROM_PTR(&screen_row_obj) },
    { MP_ROM_QSTR(MP_QSTR_text), MP_ROM_PTR(&screen_text_obj) },
    { MP_ROM_QSTR(MP_QSTR_answer), MP_ROM_PTR(&screen_answer_obj) },
};
static MP_DEFINE_CONST_DICT(screen_locals, screen_locals_table);
static MP_DEFINE_CONST_OBJ_TYPE(type_screen, MP_QSTR_Screen, MP_TYPE_FLAG_NONE, make_new, screen_make_new, attr, screen_attr, locals_dict, &screen_locals);

static const mp_rom_map_elem_t vt_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__vt) },
    { MP_ROM_QSTR(MP_QSTR_Screen), MP_ROM_PTR(&type_screen) },
    { MP_ROM_QSTR(MP_QSTR_INK), MP_ROM_INT(INK) }, { MP_ROM_QSTR(MP_QSTR_PAPER), MP_ROM_INT(PAPER) },
};
static MP_DEFINE_CONST_DICT(vt_globals, vt_globals_table);
const mp_obj_module_t vt_module = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&vt_globals };
MP_REGISTER_MODULE(MP_QSTR__vt, vt_module);
