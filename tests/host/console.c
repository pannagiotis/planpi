/* src/console.c with random text, escapes and sizes: it stays inside its memory, and another
 * size of the window doesn't change the text. See console.sh. */
#include <stdio.h>
#include <stdlib.h>
static uint16_t *text_screen;
static uint8_t font_memory[256 * 32];
#include "console_under_test.c"

const char activity;
volatile int foreground = 1;
int task_pid(void) { return 1; }
static int scarce;                              /* one in so many allocations fails */
void task_wake(const void *on) { (void)on; }
struct mem_stats memory_stats(void) { return (struct mem_stats){ .free_pages = scarce && rand() % 4 == 0 ? 0 : 100000 }; }
void *kmalloc(size_t n) { return scarce && rand() % scarce == 0 ? NULL : malloc(n); }
void kfree(void *p) { free(p); }
const uint8_t *font_glyph(uint32_t c) { static const uint8_t g[16]; (void)c; return g; }
uint8_t inb(uint16_t p) { (void)p; return 0x20; }
void outb(uint16_t p, uint8_t v) { (void)p; (void)v; }
int kvsnprintf(char *b, size_t n, const char *f, va_list a) { return vsnprintf(b, n, f, a); }
int ksnprintf(char *b, size_t n, const char *f, ...) { va_list a; va_start(a, f); int r = vsnprintf(b, n, f, a); va_end(a); return r; }
static volatile uint32_t sum;
void draw_cells(int x, int y, const uint32_t *cells, int count, int cursor, int from, int to) {
    (void)x; (void)y;
    if (cursor >= count || from < 0 || to > count) abort();
    for (int i = 0; i < count; i++) sum += cells[i];
}

static void sane(void) {
    if (row < 0 || row >= page.rows || col < 0 || col > page.cols || page.past < 0 || page.past > page.cap - page.rows
        || page.base < 0 || page.base >= page.cap || (uint32_t)page.past > page.first) abort();
}

static char *everything(void) {                 /* without empty rows at the end */
    uint32_t a = (page.first - page.past) * page.cols, b = (page.first + page.rows) * page.cols;
    size_t n = console_text(a, b, NULL, 0);
    char *s = malloc(n + 1);
    if (console_text(a, b, s, n) != n) abort();
    while (n && s[n - 1] == '\n') n--;
    s[n] = 0;
    return s;
}

static void print(int n) {
    static const char *const bits[] = { "\n", "\r", "\b", "\t", "\033[K", "\033[J", "\033[2J", "\033[H", "\033[3A", "\033[9B", "\033[200C", "\033[5D", "\033[999;999H", "\033[1J", "\033[44m", "\033[0m", "ά", "\xff", "\033[" };
    while (n--) {
        const char *s = bits[rand() % (sizeof bits / sizeof *bits)];
        char text[400];
        if (rand() % 2) { int k = rand() % 390; memset(text, 'a' + rand() % 26, k); text[k] = 0; s = text; }
        console_write(s, strlen(s));
    }
}

int main(int argc, char **argv) {
    int rounds = argc > 1 ? atoi(argv[1]) : 20000;
    text_screen = calloc(80 * 25, 2);
    console_init();
    for (int i = 0; i < rounds; i++) {          /* anything */
        scarce = rand() % 3 ? 0 : 3;
        switch (rand() % 9) {
        case 0: console_hide(true); break;
        case 1: console_hide(false); console_free(); break;
        case 2: case 3: console_resize(rand() % 340, rand() % 130); break;
        case 4: console_clear(); break;
        case 5: console_move(rand() % 400 - 20, rand() % 200 - 20); break;
        case 6: console_wrap(); break;
        case 7: console_draw(0, 0, rand(), rand(), rand()); console_draw(0, 0, page.first - rand() % 1100, (page.first - rand() % 9) * page.cols, page.first * page.cols + rand() % 5000); free(everything()); break;
        default: print(rand() % 60);
        }
        sane();
        console_column();
    }
    scarce = 0;
    console_hide(true);
    for (int i = 0; i < rounds / 100; i++) {    /* lines of text, which must stay as they are */
        console_resize(80, 24);
        console_style(GREY, 0);
        console_write("\033[0m", 4);
        console_clear();
        page.past = 0;
        for (int k = rand() % 120; k > 0; k--) {
            char line[700];
            int n = rand() % 3 ? rand() % 60 : rand() % 600;
            for (int j = 0; j < n; j++) line[j] = 'a' + rand() % 26;
            console_write(line, n);
            if (k > 1 || rand() % 2) console_write("\n", 1);
        }
        char *before = everything();
        for (int k = 0; k < 6; k++) {
            int cols = 60 + rand() % 200, at = console_column();
            console_resize(cols, 4 + rand() % 90);
            sane();
            char *now = everything();
            if (strcmp(before, now)) { printf("the text is another one at %d columns:\n%s\n----\n%s\n", cols, before, now); return 1; }
            if (console_column() != at) { printf("the cursor was at %d, now at %d\n", at, console_column()); return 1; }
            free(now);
        }
        free(before);
    }
    console_hide(false);
    console_free();
    free(text_screen);
    printf("console: %d rounds, nothing wrong\n", rounds);
    return 0;
}
