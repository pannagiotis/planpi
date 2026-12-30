/* Pictures on this computer: "image FILE W H" writes a PPM to standard output; built
 * with -fsanitize=fuzzer instead, damaged ones are tried by the million. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include "image.h"
#include "web.h"
/* What svg.c takes from the page engine, but simpler. */
struct str web_trim(struct str s) {
    while (s.n && (s.p[0] == ' ' || s.p[0] == '\n' || s.p[0] == '\t')) { s.p++; s.n--; }
    while (s.n && (s.p[s.n - 1] == ' ' || s.p[s.n - 1] == '\n' || s.p[s.n - 1] == '\t')) s.n--;
    return s;
}
bool web_is(struct str s, const char *word) { return s.n == (int)strlen(word) && !strncasecmp(s.p, word, s.n); }
bool web_color(struct str s, uint32_t *out) {
    char t[8] = "";
    if (web_is(s, "red")) { *out = 0xFFFF0000; return true; }
    if (s.n != 7 || *s.p != '#') return false;
    memcpy(t, s.p + 1, 6);
    *out = 0xFF000000 | strtoul(t, NULL, 16);
    return true;
}
void *image_alloc(size_t size) { return size && size <= 16 << 20 ? calloc(1, size) : NULL; }
void image_free(void *p) { free(p); }
int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size) {
    int w = 0, h = 0;
    if (size < 4) return 0;
    if (image_size(data, size, &w, &h) && w * h > 1 << 18) return 0;       /* only slow */
    int tw = 1 + data[size - 1] % 90, th = 1 + data[size - 2] % 90;
    uint8_t *to = malloc(tw * th * 3);
    image_decode(data, size, tw, th, 0x123456, to);
    free(to);
    return 0;
}
#ifdef SHOW
int main(int argc, char **argv) {
    static uint8_t data[16 << 20];
    FILE *f = fopen(argv[1], "rb");
    size_t n = fread(data, 1, sizeof data, f);
    int w, h;
    const char *kind = image_size(data, n, &w, &h);
    if (argc > 3) w = atoi(argv[2]), h = atoi(argv[3]);
    uint8_t *to = kind ? calloc(w * h, 3) : NULL;
    const char *wrong = kind ? image_decode(data, n, w, h, 0xFFFFFF, to) : "unknown";
    if (wrong) { fprintf(stderr, "%s\n", wrong); return 1; }
    printf("P6 %d %d 255\n", w, h);
    fwrite(to, 3, w * h, stdout);
    free(to);
}
#endif
