/* C library parts that MicroPython or GCC need, and some that the kernel needs as well. */
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#ifndef PLANPI_KERNEL
#include <math.h>
#endif

int errno;

void *memchr(const void *s, int c, size_t n) {
    for (const uint8_t *p = s; n--; p++) if (*p == (uint8_t)c) return (void *)p;
    return NULL;
}

int strncmp(const char *a, const char *b, size_t n) {
    for (; n--; a++, b++) if (*a != *b || !*a) return (uint8_t)*a - (uint8_t)*b;
    return 0;
}

char *strchr(const char *s, int c) {
    for (;; s++) {
        if (*s == (char)c) return (char *)s;
        if (!*s) return NULL;
    }
}

char *strstr(const char *s, const char *what) {
    size_t n = strlen(what);
    for (; *s || !n; s++) if (!strncmp(s, what, n)) return (char *)s;
    return NULL;
}

char *strcpy(char *d, const char *s) { memcpy(d, s, strlen(s) + 1); return d; }
char *strcat(char *d, const char *s) { strcpy(d + strlen(d), s); return d; }

char *strncpy(char *d, const char *s, size_t n) {
    size_t len = 0;
    while (len < n && s[len]) len++;
    memcpy(d, s, len);
    memset(d + len, 0, n - len);
    return d;
}

/* 64-bit division for 32-bit code; GCC calls these by name. */
uint64_t __udivmoddi4(uint64_t a, uint64_t b, uint64_t *rem) {
    uint32_t bl = b, ah = a >> 32;
    if (!(b >> 32)) {                           /* two steps of the CPU's 64/32 division */
        uint32_t qh = ah / bl, r = ah % bl, ql;
        asm("divl %4" : "=a"(ql), "=d"(r) : "a"((uint32_t)a), "d"(r), "r"(bl));
        if (rem) *rem = r;
        return (uint64_t)qh << 32 | ql;
    }
    uint64_t q = 0;
    int shift = a < b ? -1 : __builtin_clz((uint32_t)(b >> 32)) - __builtin_clz(ah);
    for (; shift >= 0; shift--) {
        q <<= 1;
        if (a >= b << shift) { a -= b << shift; q |= 1; }
    }
    if (rem) *rem = a;
    return q;
}

uint64_t __udivdi3(uint64_t a, uint64_t b) { return __udivmoddi4(a, b, NULL); }
uint64_t __umoddi3(uint64_t a, uint64_t b) { uint64_t r; __udivmoddi4(a, b, &r); return r; }

int64_t __divdi3(int64_t a, int64_t b) {
    uint64_t q = __udivmoddi4(a < 0 ? -(uint64_t)a : (uint64_t)a, b < 0 ? -(uint64_t)b : (uint64_t)b, NULL);
    return (a < 0) != (b < 0) ? -q : q;
}

int64_t __moddi3(int64_t a, int64_t b) {
    uint64_t r;
    __udivmoddi4(a < 0 ? -(uint64_t)a : (uint64_t)a, b < 0 ? -(uint64_t)b : (uint64_t)b, &r);
    return a < 0 ? -r : r;
}

int64_t __divmoddi4(int64_t a, int64_t b, int64_t *rem) {
    int64_t q = __divdi3(a, b);
    *rem = a - q * b;
    return q;
}

int __popcountsi2(unsigned v) { int n = 0; for (; v; v &= v - 1) n++; return n; }

#ifndef PLANPI_KERNEL                            /* it calculates without floats */
double copysign(double x, double y) { return __builtin_copysign(x, y); }

double log2(double x) {                         /* exact for powers of two */
    int e;
    if (!(x > 0) || isinf(x)) return log(x);
    double m = frexp(x, &e);
    return m == 0.5 ? e - 1 : e + log(m) / M_LN2;
}
#endif
