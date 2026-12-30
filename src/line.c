/* Typing a line: moving in it, changing it, and for the shell history and Tab.
 * Positions are in bytes of UTF-8; each character takes one cell. Lines are wrapped
 * here instead of by the screen, which works the same on every terminal. */
#include "kernel.h"

struct line { char *buf; size_t n, pos, start; };   /* start: the cells of the line before the text */

static bool inside(char c) { return (c & 0xC0) == 0x80; }      /* not the first byte of a character */
static size_t cell(struct line *l, size_t pos) { return l->start + utf8_length(l->buf, pos); }

static size_t before(struct line *l, size_t pos) {
    if (pos) do pos--; while (pos && inside(l->buf[pos]));
    return pos;
}

static size_t after(struct line *l, size_t pos) {
    if (pos < l->n) do pos++; while (pos < l->n && inside(l->buf[pos]));
    return pos;
}

static void move_to(struct line *l, size_t pos) {
    size_t wide = console_columns(), col = cell(l, pos) % wide;
    int down = (int)(cell(l, pos) / wide) - (int)(cell(l, l->pos) / wide);
    if (down) kprintf("\033[%d%c", down < 0 ? -down : down, down < 0 ? 'A' : 'B');
    if (down || pos != l->pos) {
        kputc('\r');
        if (col) kprintf("\033[%uC", col);
    }
    l->pos = pos;
}

/* Prints the text from the cursor on, which ends up behind it. */
static void show_rest(struct line *l) {
    while (l->pos < l->n) {
        size_t next = after(l, l->pos);
        console_write(l->buf + l->pos, next - l->pos);
        l->pos = next;
        if (cell(l, next) % console_columns() == 0) console_wrap();
    }
}

static void insert(struct line *l, const char *s, size_t len, size_t cap) {
    if (len > cap - 1 - l->n) return;
    size_t end = l->pos + len;
    memmove(l->buf + end, l->buf + l->pos, l->n - l->pos);
    memcpy(l->buf + l->pos, s, len);
    l->n += len;
    show_rest(l);
    move_to(l, end);
}

/* Removes the characters from "from" up to "to", and leaves the cursor there. */
static void delete(struct line *l, size_t from, size_t to) {
    if (from >= to) return;
    move_to(l, from);
    memmove(l->buf + from, l->buf + to, l->n - to);
    l->n -= to - from;
    show_rest(l);
    kprintf("\033[J");
    move_to(l, from);
}

static void begin(struct line *l) {
    l->start = console_column();
    if (l->start && l->start % console_columns() == 0) console_wrap();
}

int edit_line(char *buf, size_t cap, const struct line_hooks *hooks) {
    struct line l = { .buf = buf };
    int age = 0;                                /* 0: the new line, 1: the one before it, ... */
    char *draft = NULL;                         /* the new line, while looking at older ones */
    bool tab = false;                           /* the last key was Tab */
    int result;
    keys_raw(hooks != NULL);                   /* a prompt sees Ctrl-C in its turn */
    begin(&l);
    if (hooks && hooks->indent && !input_pasting()) for (int i = 0; i < *hooks->indent; i++) insert(&l, " ", 1, cap);
    for (;;) {
        int c = read_key();
        bool again = tab;
        tab = c == '\t';
        if (!c || c == CTRL('C')) { move_to(&l, l.n); kprintf("^C\n"); result = LINE_INTERRUPTED; break; }
        if (c == CTRL('D') && !l.n) { kputc('\n'); result = LINE_EOF; break; }
        if (c == '\n') { move_to(&l, l.n); kputc('\n'); buf[l.n] = 0; result = l.n; break; }
        switch (c) {
        case '\b': {
            size_t from = before(&l, l.pos), spaces = 0;
            while (spaces < l.pos && buf[spaces] == ' ') spaces++;
            if (hooks && hooks->indent && l.pos && spaces == l.pos) from = (l.pos - 1) / 4 * 4;
            delete(&l, from, l.pos);
            break;
        }
        case KEY_DELETE: case CTRL('D'): delete(&l, l.pos, after(&l, l.pos)); break;
        case KEY_LEFT: move_to(&l, before(&l, l.pos)); break;
        case KEY_RIGHT: move_to(&l, after(&l, l.pos)); break;
        case KEY_HOME: case CTRL('A'): move_to(&l, 0); break;
        case KEY_END: case CTRL('E'): move_to(&l, l.n); break;
        case CTRL('U'): delete(&l, 0, l.pos); break;
        case CTRL('K'): delete(&l, l.pos, l.n); break;
        case CTRL('W'): case KEY_LEFT | KEY_CTRL: case KEY_RIGHT | KEY_CTRL: {
            size_t p = l.pos;
            if (c == (KEY_RIGHT | KEY_CTRL)) {
                while (p < l.n && buf[p] == ' ') p++;
                while (p < l.n && buf[p] != ' ') p++;
            } else {
                while (p && buf[p - 1] == ' ') p--;
                while (p && buf[p - 1] != ' ') p--;
            }
            if (c == CTRL('W')) delete(&l, p, l.pos);
            else move_to(&l, p);
            break;
        }
        case KEY_UP: case KEY_DOWN: {
            if (!hooks || (c == KEY_DOWN && !age)) break;
            const char *s = c == KEY_UP ? hooks->recall(age + 1) : age > 1 ? hooks->recall(age - 1) : draft ? draft : "";
            if (!s) break;
            if (!age) {
                buf[l.n] = 0;
                kfree(draft);
                draft = kmalloc(l.n + 1);
                if (draft) memcpy(draft, buf, l.n + 1);
            }
            age += c == KEY_UP ? 1 : -1;
            delete(&l, 0, l.n);
            insert(&l, s, strlen(s), cap);
            break;
        }
        case '\t': {
            if (!hooks) break;
            char add[NAME_CAP + 2];
            buf[l.n] = 0;
            if (hooks->complete(buf, l.pos, add)) insert(&l, add, strlen(add), cap);
            else if (again) {                   /* second Tab: show what there is */
                size_t pos = l.pos;
                move_to(&l, l.n);
                if (!hooks->list(buf, pos)) { move_to(&l, pos); break; }
                hooks->prompt();
                begin(&l);
                l.pos = 0;
                show_rest(&l);
                move_to(&l, pos);
            }
            break;
        }
        default: {
            char bytes[4];
            if ((c >= ' ' && c < 127) || (c >= 0xA0 && c < KEY_UP)) insert(&l, bytes, utf8_put(c, bytes), cap);
        }
        }
    }
    kfree(draft);
    keys_raw(false);
    return result;
}

#ifndef USER_PROGRAM                            /* those ask the kernel; only the prompt of Python is theirs */
int read_line(char *buf, size_t cap) { return edit_line(buf, cap, NULL); }
#endif
