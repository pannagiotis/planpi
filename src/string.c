#include "kernel.h"

void *memset(void *d, int c, size_t n) {
    uint8_t *p = d;
    typedef uint32_t __attribute__((may_alias, aligned(1))) word;
    for (uint32_t all = (uint8_t)c * 0x01010101u; n >= 4; n -= 4, p += 4) *(word *)p = all;
    while (n--) *p++ = c;
    return d;
}
void *memcpy(void *d, const void *s, size_t n) {
    void *to = d;
    size_t words = n / 4;
    n %= 4;
    asm volatile("rep movsl" : "+D"(to), "+S"(s), "+c"(words) :: "memory");
    asm volatile("rep movsb" : "+D"(to), "+S"(s), "+c"(n) :: "memory");
    return d;
}

void *memmove(void *d, const void *s, size_t n) {
    uint8_t *a = d;
    const uint8_t *b = s;
    if (a <= b || a >= b + n) return memcpy(d, s, n);   /* copies upwards, so overlap is fine */
    typedef uint32_t __attribute__((may_alias, aligned(1))) word;
    for (; n >= 4 && a - b >= 4; n -= 4) *(word *)(a + n - 4) = *(const word *)(b + n - 4);
    while (n--) a[n] = b[n];
    return d;
}

int memcmp(const void *a, const void *b, size_t n) {
    const uint8_t *x = a, *y = b;
    typedef uint32_t __attribute__((may_alias, aligned(1))) word;
    for (; n >= 4 && *(const word *)x == *(const word *)y; n -= 4) x += 4, y += 4;
    for (; n--; x++, y++) if (*x != *y) return *x - *y;
    return 0;
}

size_t strlen(const char *s) { size_t n = 0; while (s[n]) n++; return n; }

int strcmp(const char *a, const char *b) {
    while (*a && *a == *b) a++, b++;
    return (uint8_t)*a - (uint8_t)*b;
}

void strlcpy(char *d, const char *s, size_t cap) {
    while (cap > 1 && *s) *d++ = *s++, cap--;
    if (cap) *d = 0;
}

struct out { char *buf; size_t cap, len; };

static void put(struct out *o, char c) {
    if (o->len + 1 < o->cap) o->buf[o->len++] = c;
}

int kvsnprintf(char *buf, size_t cap, const char *fmt, va_list ap) {
    struct out o = { buf, cap, 0 };
    for (; *fmt; fmt++) {
        if (*fmt != '%') { put(&o, *fmt); continue; }
        fmt++;
        bool left = false, zero = false;
        for (; *fmt == '-' || *fmt == '0'; fmt++) *fmt == '-' ? (left = true) : (zero = true);
        size_t width = 0;
        while (*fmt >= '0' && *fmt <= '9') width = width * 10 + *fmt++ - '0';
        if (!*fmt) break;

        char tmp[12], *end = tmp + sizeof tmp;
        const char *s = end;
        size_t len;
        bool neg = false;
        uint32_t v, base = 10;
        switch (*fmt) {
        case 's': s = va_arg(ap, const char *); if (!s) s = "(null)"; len = strlen(s); break;
        case 'c': tmp[0] = va_arg(ap, int); s = tmp; len = 1; break;
        case 'd': case 'u': case 'x': case 'p': {
            v = va_arg(ap, uint32_t);
            if (*fmt == 'd' && (int32_t)v < 0) neg = true, v = -v;
            if (*fmt == 'x' || *fmt == 'p') base = 16;
            if (*fmt == 'p') zero = true, width = 8;
            char *p = end;
            do *--p = "0123456789abcdef"[v % base]; while (v /= base);
            s = p;
            len = end - p;
            break;
        }
        default: tmp[0] = *fmt; s = tmp; len = 1; break;
        }
        size_t pad = width > len + neg ? width - len - neg : 0;
        if (neg && zero) put(&o, '-');
        if (!left) while (pad) put(&o, zero ? '0' : ' '), pad--;
        if (neg && !zero) put(&o, '-');
        while (len--) put(&o, *s++);
        while (pad) put(&o, ' '), pad--;
    }
    if (cap) buf[o.len] = 0;
    return o.len;
}

int ksnprintf(char *buf, size_t cap, const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    int n = kvsnprintf(buf, cap, fmt, ap);
    va_end(ap);
    return n;
}
