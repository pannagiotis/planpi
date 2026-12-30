/* The text console, mirrored to COM1. On the screen in VGA's 80x25 text mode, where row 0 is
 * a status bar; or, while there are graphics, in a window: in any size, and with the rows
 * that have gone off at the top. */
#include "kernel.h"

#define TOP 1
#define PAST 1000                               /* rows to keep above the window */
#define CODE 0x1FFFFF                           /* of a cell: color << 24 | WRAP | character */
#define WRAP 0x200000                           /* in the last cell of a row: the line goes on in the next one */
#define BLANK ((uint32_t)GREY << 24 | ' ')
#define LABEL 4                                 /* cells for the keyboard layout */
#define COM1 0x3F8

static volatile uint16_t *const vga = (uint16_t *)0xB8000;
static uint32_t status[SCREEN_W], text_rows[SCREEN_W * SCREEN_H];
/* A ring of rows: "past" old ones, then those that can be seen, from "base" on. "first" is the
 * number of that one, counted since the last change of size. */
static struct page { uint32_t *cells; int cols, rows, cap, base, past; uint32_t first; }
    page = { text_rows, SCREEN_W, SCREEN_H, SCREEN_H, 0, 0, 0 };
static uint32_t *unused;                        /* to be freed */
static bool hidden;
volatile uint32_t console_changes;
static int row, col;
static uint8_t color = GREY;
static bool styled;                             /* the serial terminal has a color set */

volatile bool console_positioned;

/* Unicode for the upper half of the VGA character set (code page 437). */
static const uint16_t cp437[128] = {
    0x00c7, 0x00fc, 0x00e9, 0x00e2, 0x00e4, 0x00e0, 0x00e5, 0x00e7, 0x00ea, 0x00eb, 0x00e8, 0x00ef,
    0x00ee, 0x00ec, 0x00c4, 0x00c5, 0x00c9, 0x00e6, 0x00c6, 0x00f4, 0x00f6, 0x00f2, 0x00fb, 0x00f9,
    0x00ff, 0x00d6, 0x00dc, 0x00a2, 0x00a3, 0x00a5, 0x20a7, 0x0192, 0x00e1, 0x00ed, 0x00f3, 0x00fa,
    0x00f1, 0x00d1, 0x00aa, 0x00ba, 0x00bf, 0x2310, 0x00ac, 0x00bd, 0x00bc, 0x00a1, 0x00ab, 0x00bb,
    0x2591, 0x2592, 0x2593, 0x2502, 0x2524, 0x2561, 0x2562, 0x2556, 0x2555, 0x2563, 0x2551, 0x2557,
    0x255d, 0x255c, 0x255b, 0x2510, 0x2514, 0x2534, 0x252c, 0x251c, 0x2500, 0x253c, 0x255e, 0x255f,
    0x255a, 0x2554, 0x2569, 0x2566, 0x2560, 0x2550, 0x256c, 0x2567, 0x2568, 0x2564, 0x2565, 0x2559,
    0x2558, 0x2552, 0x2553, 0x256b, 0x256a, 0x2518, 0x250c, 0x2588, 0x2584, 0x258c, 0x2590, 0x2580,
    0x03b1, 0x00df, 0x0393, 0x03c0, 0x03a3, 0x03c3, 0x00b5, 0x03c4, 0x03a6, 0x0398, 0x03a9, 0x03b4,
    0x221e, 0x03c6, 0x03b5, 0x2229, 0x2261, 0x00b1, 0x2265, 0x2264, 0x2320, 0x2321, 0x00f7, 0x2248,
    0x00b0, 0x2219, 0x00b7, 0x221a, 0x207f, 0x00b2, 0x25a0, 0x00a0,
};

static void serial_putc(char c) {
    while (!(inb(COM1 + 5) & 0x20)) { }
    outb(COM1, c);
}

/* ---- the text screen's font ----
 * It has room for 256 characters. Those of code page 437 are there at the start; others
 * are loaded when they appear, in place of ones that aren't on the screen. */
static uint32_t slots[256];                     /* the character in each place; 0 = that of the BIOS */

static void load_glyph(int slot, const uint8_t *rows) {
    static const uint8_t ports[5][2] = { { 0xC4, 2 }, { 0xC4, 4 }, { 0xCE, 4 }, { 0xCE, 5 }, { 0xCE, 6 } };
    static const uint8_t access[5] = { 4, 7, 2, 0, 4 };     /* plane 2, at 0xA0000 */
    uint8_t before[5];
    for (int i = 0; i < 5; i++) {
        outb(0x300 + ports[i][0], ports[i][1]);
        before[i] = inb(0x301 + ports[i][0]);
        outb(0x301 + ports[i][0], access[i]);
    }
    volatile uint8_t *to = (volatile uint8_t *)0xA0000 + slot * 32;
    for (int i = 0; i < 16; i++) to[i] = rows[i];
    for (int i = 0; i < 5; i++) {
        outb(0x300 + ports[i][0], ports[i][1]);
        outb(0x301 + ports[i][0], before[i]);
    }
}

static uint32_t *row_at(const struct page *p, int r) { return p->cells + (p->base + p->cap + r) % p->cap * p->cols; }

static uint8_t slot_for(uint32_t code) {
    if (code >= ' ' && code < 127) return code;
    for (int i = 1; i < 256; i++) if (slots[i] == code) return i;
    bool used[256] = { false };
    for (int i = 0; i < SCREEN_W * (SCREEN_H + TOP); i++) {    /* only while the page is text_rows */
        uint32_t c = (i < SCREEN_W ? status[i] : text_rows[i - SCREEN_W]) & CODE;
        if (c < ' ' || c >= 127) for (int k = 1; k < 256; k++) if (slots[k] == c) used[k] = true;
    }
    /* The card continues places C0 to DF to the right, which only lines want. */
    bool lines = code >= 0x2500 && code < 0x25A0;
    for (int round = 0; round < 2; round++)
        for (int i = 255; i > 0; i--) {
            if ((i >= ' ' && i < 127) || used[i] || ((i >= 0xC0 && i < 0xE0) != lines && !round)) continue;
            slots[i] = code;
            load_glyph(i, font_glyph(code));
            return i;
        }
    return '?';
}

static void show_cell(int i, uint32_t cell) { vga[i] = slot_for(cell & CODE) | (cell >> 24 << 8); }

static void set_cell(int r, int c, uint8_t style, uint32_t code) {
    uint32_t cell = (uint32_t)style << 24 | code;
    row_at(&page, r)[c] = cell;
    if (!hidden) show_cell((r + TOP) * SCREEN_W + c, cell);
}

static void set_status(int i, uint32_t c) {
    status[i] = 0x1Fu << 24 | c;
    if (!hidden) show_cell(i, status[i]);
}

static void show_all(void) {
    if (hidden) return;
    for (int r = 0; r < SCREEN_H; r++) for (int c = 0; c < SCREEN_W; c++) show_cell((r + TOP) * SCREEN_W + c, row_at(&page, r)[c]);
}

static void blank_row(uint32_t *cells, int cols) { for (int i = 0; i < cols; i++) cells[i] = BLANK; }
static int shown_column(void) { return col < page.cols ? col : page.cols - 1; }

static void move_cursor(void) {                 /* after every change */
    console_changes++;
    if (hidden) { task_wake(&activity); return; }
    uint16_t pos = (row + TOP) * SCREEN_W + shown_column();
    outb(0x3D4, 0x0F); outb(0x3D5, pos);
    outb(0x3D4, 0x0E); outb(0x3D5, pos >> 8);
}

static void scroll(void) {
    page.base = (page.base + 1) % page.cap;
    page.first++;
    if (page.past < page.cap - page.rows) page.past++;
    blank_row(row_at(&page, page.rows - 1), page.cols);
}

static void newline(void) {
    col = 0;
    if (++row < page.rows) return;
    row = page.rows - 1;
    scroll();
    show_all();
}

static void mark_wrapped(void) { row_at(&page, row)[page.cols - 1] |= WRAP; }

/* A full row wraps when the next character arrives, as on a serial terminal,
 * so the last column can be filled without scrolling. */
static void put_cell(uint32_t c) {
    if (col >= page.cols) { mark_wrapped(); newline(); }
    set_cell(row, col++, color, c);
}

static uint8_t from_ansi(int c) { return "\0\4\2\6\1\5\3\7"[c & 7]; }

static void ansi_color(int n) {
    uint8_t fg = color & 15, bg = color >> 4;
    if (n == 0) fg = GREY, bg = 0;
    else if (n == 1) fg |= 8;
    else if (n == 7) { uint8_t t = fg & 7; fg = bg; bg = t; }
    else if (n >= 30 && n <= 37) fg = (fg & 8) | from_ansi(n - 30);
    else if (n == 39) fg = GREY;
    else if (n >= 40 && n <= 47) bg = from_ansi(n - 40);
    else if (n == 49) bg = 0;
    else if (n >= 90 && n <= 97) fg = 8 | from_ansi(n - 90);
    color = bg << 4 | fg;
}

static int clamp(int v, int lo, int hi) { return v < lo ? lo : v > hi ? hi : v; }

/* Executes ESC [ params final. */
static void ansi(char final, const int *p, int n) {
    int cols = page.cols, rows = page.rows;
    int one = p[0] ? p[0] : 1, at = row * cols + shown_column(), from = at, to = at;
    switch (final) {
    case 'm': for (int i = 0; i <= n; i++) ansi_color(p[i]); return;
    case 'A': row = clamp(row - one, 0, rows - 1); return;
    case 'B': row = clamp(row + one, 0, rows - 1); return;
    case 'C': col = clamp(col + one, 0, cols - 1); return;
    case 'D': col = clamp(shown_column() - one, 0, cols - 1); return;
    case 'G': col = clamp(one - 1, 0, cols - 1); return;
    case 'H': case 'f':
        row = clamp(one - 1, 0, rows - 1);
        col = clamp((p[1] ? p[1] : 1) - 1, 0, cols - 1);
        return;
    case 'K':
        if (p[0]) from = row * cols;
        to = p[0] == 1 ? at + 1 : (row + 1) * cols;
        break;
    case 'J':
        if (p[0]) from = 0;
        to = p[0] == 1 ? at + 1 : rows * cols;
        break;
    }
    for (; from < to; from++) set_cell(from / cols, from % cols, color, ' ');
}

/* VGA side of the output: decodes escapes and UTF-8. */
static void put_vga(uint8_t c) {
    static int state, params[4], n;             /* 0 text, 1 after ESC, 2 in ESC [ */
    static uint32_t code, more;                 /* UTF-8 sequence in progress */
    if (state == 1) {
        state = c == '[' ? 2 : 0;
        n = 0;
        memset(params, 0, sizeof params);
    } else if (state == 2) {
        if (c >= '0' && c <= '9') { if (params[n] < 1000) params[n] = params[n] * 10 + c - '0'; }
        else if (c == ';') { if (n < 3) n++; }
        else if (c >= '@') { state = 0; ansi(c, params, n); }
    } else if (c >= 0x80) {
        if (c >= 0xC0) {
            more = c >= 0xF0 ? 3 : c >= 0xE0 ? 2 : 1;
            code = c & (0x3F >> more);
        } else if (more) {
            code = code << 6 | (c & 0x3F);
            if (--more) return;
            put_cell(code >= 0xA0 && code < 0x110000 ? code : 0xFFFD);
        }
    } else if (c == 27) state = 1;
    else if (c == '\n') newline();
    else if (c == '\r') col = 0;
    else if (c == '\b') {
        if (col) col--;
        else if (row > 0) row--, col = page.cols - 1;
    } else if (c == '\t') {
        do put_cell(' '); while (col % 8);
    } else if (c >= ' ') put_cell(c);
}

static void put_raw(char c) {
    if (c == '\n') serial_putc('\r');
    serial_putc(c);
    put_vga(c);
}

static void clear_screen(bool keep) {           /* keep: what was there can still be scrolled to */
    if (keep && page.cap > page.rows) for (int n = row + (col > 0); n > 0; n--) scroll();
    for (int r = 0; r < page.rows; r++) blank_row(row_at(&page, r), page.cols);
    show_all();
    row = col = 0;
    move_cursor();
}

/* ---- other sizes ---- */
static int row_length(const uint32_t *cells, int cols) {    /* without the empty cells at the end */
    if (cells[cols - 1] & WRAP) return cols;
    while (cols && (cells[cols - 1] & CODE) == ' ' && !(cells[cols - 1] >> 28)) cols--;
    return cols;
}

/* Puts the page into other memory of another size. Lines that went on in the next row are joined
 * and divided again. */
static void move_page(uint32_t *cells, int cols, int rows, int cap) {
    struct page old = page, new = { cells, cols, rows, cap, 0, 0, 0 };
    int last = old.rows - 1, n = 0, x = 0, top = 0, cursor_row = -1, cursor_col = 0;
    while (last > row && !row_length(row_at(&old, last), old.cols)) last--;
    uint32_t *to = row_at(&new, 0);
    blank_row(to, cols);
/* Not further than what can be seen with the cursor in the first row: without rows above, that one would be overwritten. */
#define NEXT_ROW() do { if (cursor_row >= 0 && n + 1 >= cursor_row + rows) goto done; n++, x = 0, to = row_at(&new, n % cap), blank_row(to, cols); } while (0)
    for (int r = -old.past; r <= last; r++) {
        const uint32_t *from = row_at(&old, r);
        int length = row_length(from, old.cols);
        if (r == row && col > length) length = col;
        if (!r) top = n;
        for (int i = 0; i <= length; i++) {
            if (x == cols && (i < length || (r == row && i == col))) { to[cols - 1] |= WRAP; NEXT_ROW(); }
            if (r == row && i == col) cursor_row = n, cursor_col = x;
            if (i < length) to[x++] = from[i] & ~WRAP;
        }
        if (r < last && !(from[old.cols - 1] & WRAP)) NEXT_ROW();
    }
done:;
    int total = n + 1;
    if (total - top > rows || last == old.rows - 1) top = total > rows ? total - rows : 0;
    for (int r = total; r < top + rows; r++) blank_row(row_at(&new, r % cap), cols);
    new.first = top;
    new.base = top % cap;
    new.past = top < cap - rows ? top : cap - rows;
    page = new;
    row = cursor_row - top;
    col = cursor_col;
}

/* Only for the window. Returns whether it has this size now. */
bool console_resize(int cols, int rows) {
    cols = clamp(cols, 20, 320);
    rows = clamp(rows, 4, 120);
    uint32_t f = irq_save();
    bool ok = page.cols == cols && page.rows == rows && page.cells != text_rows;
    if (hidden && !ok) {
        int cap = rows + PAST;
        uint32_t *cells = memory_stats().free_pages > 1024 ? kmalloc(cap * cols * 4) : NULL;
        if (!cells) cells = kmalloc((cap = rows) * cols * 4);
        if (cells) {
            uint32_t *old = page.cells;
            move_page(cells, cols, rows, cap);
            if (old != text_rows) kfree(old);
            ok = true;
        }
        move_cursor();
    }
    irq_restore(f);
    return ok;
}

int console_columns(void) { return page.cols; }
int console_rows(void) { return page.rows; }

void console_free(void) {                       /* after console_hide(false) */
    uint32_t f = irq_save();
    kfree(unused);
    unused = NULL;
    irq_restore(f);
}

static void serial_puts(const char *s) { while (*s) serial_putc(*s++); }

void console_init(void) {
    for (int i = 0; i < 128; i++) slots[128 + i] = cp437[i];
    outb(COM1 + 1, 0x00);                       /* no interrupts yet */
    outb(COM1 + 3, 0x80);                       /* set divisor: 115200 baud */
    outb(COM1 + 0, 0x01); outb(COM1 + 1, 0x00);
    outb(COM1 + 3, 0x03);                       /* 8N1 */
    outb(COM1 + 2, 0xC7);                       /* enable and clear FIFOs */
    outb(COM1 + 4, 0x0B);                       /* DTR, RTS, OUT2 (IRQ gate) */
    for (int i = 0; i < SCREEN_W; i++) set_status(i, ' ');
    clear_screen(false);
    console_status(" Plan Π");
}

void console_clear(void) {
    uint32_t f = irq_save();
    clear_screen(!console_positioned);
    console_positioned = false;
    serial_puts("\033[2J\033[H");
    irq_restore(f);
}

void console_move(int x, int y) {
    char seq[16];
    uint32_t f = irq_save();
    x = clamp(x, 0, page.cols - 1);
    y = clamp(y, 0, page.rows - 1);
    ksnprintf(seq, sizeof seq, "\033[%d;%dH", y + 1, x + 1);
    console_positioned = true;
    row = y;
    col = x;
    move_cursor();
    serial_puts(seq);
    irq_restore(f);
}

void console_style(int fg, int bg) {
    static const char ansi[] = "04261537";      /* VGA and ANSI swap red and blue */
    char seq[16];
    fg &= 15;
    bg &= 7;
    bool plain = fg == GREY && !bg;
    if (plain) strlcpy(seq, "\033[0m", sizeof seq);
    else ksnprintf(seq, sizeof seq, "\033[%c%c;4%cm", fg < 8 ? '3' : '9', ansi[fg & 7], ansi[bg]);
    uint32_t f = irq_save();
    color = bg << 4 | fg;
    if (!plain || styled) serial_puts(seq);
    styled = !plain;
    irq_restore(f);
}

void console_color(uint8_t c) { color = c; }

void console_hide(bool hide) {
    uint32_t f = irq_save();
    hidden = hide;
    if (hide) console_resize(SCREEN_W, SCREEN_H);
    else {
        if (page.cells != text_rows) {          /* also after a panic: then nothing may be freed here */
            unused = page.cells;
            move_page(text_rows, SCREEN_W, SCREEN_H, SCREEN_H);
        }
        for (int i = 0; i < SCREEN_W; i++) show_cell(i, status[i]);
        show_all();
    }
    move_cursor();
    irq_restore(f);
}

/* Places in the text are row * columns + column, with rows counted as page.first is. */
struct console_place console_place(void) { return (struct console_place){ page.cols, page.rows, page.past, page.first }; }

static int inside(uint32_t place, int cols) {   /* the same, from the first row that can be seen; at most "past" before it */
    int at = (int32_t)(place - page.first * cols);
    return clamp(at, -page.past * cols, page.rows * cols);
}

void console_draw(int x, int y, uint32_t top, uint32_t from, uint32_t to) {
    int cols = page.cols, shift = inside(top * cols, cols) / cols, a = inside(from, cols), b = inside(to, cols);
    if (shift > 0) shift = 0;
    for (int r = 0; r < page.rows; r++) {
        int at = (r + shift) * cols;
        draw_cells(x, y + r * 16, row_at(&page, r + shift), cols, r + shift == row ? shown_column() : -1,
                   clamp(a - at, 0, cols), clamp(b - at, 0, cols));
    }
}

/* The text between two places, as UTF-8 without a 0; with out NULL, only how long it is. */
size_t console_text(uint32_t from, uint32_t to, char *out, size_t cap) {
    size_t n = 0;
    uint32_t f = irq_save();
    int cols = page.cols, a = inside(from, cols), b = inside(to, cols);
    int start = a + page.past * cols, end = b + page.past * cols;   /* from the oldest row: never negative */
    for (int r = start / cols; r * cols < end; r++) {
        const uint32_t *cells = row_at(&page, r - page.past);
        int i = r * cols < start ? start % cols : 0, stop = row_length(cells, cols), all = end - r * cols;
        for (; i < stop && i < all; i++) {
            char bytes[4];
            size_t size = utf8_put(cells[i] & CODE, bytes);
            if (out && n + size > cap) goto full;
            if (out) memcpy(out + n, bytes, size);
            n += size;
        }
        if (all > cols && !(cells[cols - 1] & WRAP)) {
            if (out && n == cap) goto full;
            if (out) out[n] = '\n';
            n++;
        }
    }
full:
    irq_restore(f);
    return n;
}

int console_column(void) {                      /* counted from where the line began, maybe rows above */
    uint32_t f = irq_save();
    int at = col;
    for (int r = row - 1; r >= -page.past && row_at(&page, r)[page.cols - 1] & WRAP; r--) at += page.cols;
    irq_restore(f);
    return at;
}

void console_leave(void) {
    if (!console_positioned || foreground != task_pid()) return;
    console_style(GREY, 0);
    console_clear();
}

void console_wrap(void) {
    uint32_t f = irq_save();
    if (col >= page.cols) mark_wrapped();
    put_raw('\n');
    move_cursor();
    irq_restore(f);
}

void console_status(const char *text) {
    uint32_t f = irq_save();
    const char *end = text + strlen(text);
    for (int i = 0; i < SCREEN_W - LABEL; i++) set_status(i, text < end ? utf8_next(&text, end) : ' ');
    irq_restore(f);
}

void console_label(const char *layout) {
    uint32_t f = irq_save();
    for (int i = SCREEN_W - LABEL; i < SCREEN_W; i++) {
        char c = *layout ? *layout++ : ' ';
        set_status(i, c >= 'a' && c <= 'z' ? c - 32 : c);
    }
    irq_restore(f);
}

void kputc(char c) {
    uint32_t f = irq_save();
    put_raw(c);
    move_cursor();
    irq_restore(f);
}

void console_write(const char *s, size_t n) {
    while (n) {                                 /* bounded time with interrupts off */
        uint32_t f = irq_save();
        for (int i = 0; i < 256 && n; i++, n--) put_raw(*s++);
        move_cursor();
        irq_restore(f);
    }
}

void kprintf(const char *fmt, ...) {
    char buf[256];
    va_list ap;
    va_start(ap, fmt);
    kvsnprintf(buf, sizeof buf, fmt, ap);
    va_end(ap);
    uint32_t f = irq_save();                    /* keep each message in one piece */
    for (char *p = buf; *p; p++) put_raw(*p);
    move_cursor();
    irq_restore(f);
}
