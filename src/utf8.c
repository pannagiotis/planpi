/* UTF-8, for the kernel and for programs. */
#include "kernel.h"

/* Reads one UTF-8 character; a wrong one counts as U+FFFD. */
uint32_t utf8_next(const char **s, const char *end) {
    uint32_t c = (uint8_t)*(*s)++;
    if (c < 0x80) return c;
    int more = c >= 0xF0 ? 3 : c >= 0xE0 ? 2 : c >= 0xC0 ? 1 : 0;
    if (!more) return 0xFFFD;
    c &= 0x3F >> more;
    while (more--) {
        if (*s >= end || (**s & 0xC0) != 0x80) return 0xFFFD;
        c = c << 6 | (*(*s)++ & 0x3F);
    }
    return c;
}

int utf8_put(uint32_t c, char out[4]) {
    if (c < 0x80) { out[0] = c; return 1; }
    if (c < 0x800) { out[0] = 0xC0 | c >> 6; out[1] = 0x80 | (c & 0x3F); return 2; }
    if (c < 0x10000) { out[0] = 0xE0 | c >> 12; out[1] = 0x80 | (c >> 6 & 0x3F); out[2] = 0x80 | (c & 0x3F); return 3; }
    out[0] = 0xF0 | c >> 18; out[1] = 0x80 | (c >> 12 & 0x3F); out[2] = 0x80 | (c >> 6 & 0x3F); out[3] = 0x80 | (c & 0x3F);
    return 4;
}

size_t utf8_length(const char *s, size_t bytes) {
    size_t n = 0;
    for (size_t i = 0; i < bytes; i++) n += (s[i] & 0xC0) != 0x80;
    return n;
}
