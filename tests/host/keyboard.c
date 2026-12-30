/* Feeds src/keyboard.c damaged layouts and settings, and random keys. See keyboard.sh. */
#include <stdio.h>
#include <stdlib.h>
#include "keyboard_under_test.c"

void planpi_strlcpy(char *d, const char *s, size_t cap) {
    size_t n = strlen(s);
    if (n >= cap) n = cap - 1;
    memmove(d, s, n);
    d[n] = 0;
}
void *kmalloc(size_t n) { return rand() % 50 ? malloc(n) : NULL; }
void kfree(void *p) { free(p); }
volatile int screen_owner;
static uint32_t last;
void screen_key(int key) { last = key; }
void screen_layout(void) { }
void input_push(int key) { last = key; }
void console_label(const char *s) { if (strlen(s) >= 8) abort(); }
bool task_kill(int pid) { (void)pid; return true; }
void irq_install(int irq, void (*handler)(void)) { (void)irq; (void)handler; }
static uint8_t port;
uint8_t inb(uint16_t p) { (void)p; return port; }
void outb(uint16_t p, uint8_t v) { (void)p; (void)v; }
bool path_join(const char *base, const char *path, char out[PATH_CAP]) { return snprintf(out, PATH_CAP, "%s/%s", base, path) < PATH_CAP; }
static uint32_t changes;
uint32_t fs_changes(const char *path) { (void)path; return changes; }

static char files[64][8000];
static size_t sizes[64];
static int count_of_files;
static char *damaged(const char *from, size_t n, size_t *size) {
    char *out = malloc(n + 1);                  /* as fs_read: a zero at the end */
    memcpy(out, from, n);
    for (int i = rand() % 12; i-- > 0 && n;) {
        size_t at = rand() % n;
        switch (rand() % 4) {
        case 0: out[at] = rand(); break;
        case 1: out[at] = "\n :\xF0\xCE"[rand() % 5]; break;
        case 2: n = at; break;
        case 3: memmove(out + at, out + at + 1, n - at - 1); n--; break;
        }
    }
    out = realloc(out, n + 1);
    out[n] = 0;
    *size = n;
    return out;
}
char *fs_read(const char *path, size_t *size) {
    size_t unused;
    if (!size) size = &unused;
    if (rand() % 20 == 0) return NULL;
    if (strcmp(path, SETTINGS)) { int i = rand() % count_of_files; return damaged(files[i], sizes[i], size); }
    static const char *const lines[] = { "keyboard: us gr", "keyboard: us,gr de  fr xx yy zz aa bb cc dd", "keyboard:", "keyboard: averyveryverylongname us",
        "switch: ctrl+space", "switch: none", "switch: ctrl+shift", "switch: something quite different", "", "# note" };
    char text[400] = "";
    for (int i = rand() % 5; i-- > 0;) { strcat(text, lines[rand() % 10]); strcat(text, "\n"); }
    return damaged(text, strlen(text), size);
}

int main(int argc, char **argv) {
    int rounds = atoi(argv[1]);
    for (int i = 2; i < argc && count_of_files < 64; i++) {
        FILE *f = fopen(argv[i], "rb");
        sizes[count_of_files] = fread(files[count_of_files], 1, sizeof files[0], f);
        fclose(f);
        count_of_files++;
    }
    parse(us, sizeof us - 1, &base);
    layouts[0] = base;
    for (int r = 0; r < rounds; r++) {
        changes++;
        keyboard_update();
        if (count < 1 || count > MAX_LAYOUTS || current < 0 || current >= count) abort();
        for (int i = 0; i < 200; i++) {
            port = rand();
            keyboard_irq();
            char out[4];
            if (last < KEY_UP) utf8_put(last, out);
        }
    }
    printf("ok    %d damaged sets of layouts and settings\n", rounds);
}
