/* Random numbers that can't be guessed, which encryption depends on.
 *
 * A pool of 64 bytes is stirred with the rounds of ChaCha20. What goes in and comes out
 * is only its first half. In go the moments at which interrupts happen, to the
 * nanosecond, and the numbers of the CPU's own generator if it has one. */
#include "kernel.h"

static uint32_t pool[16] = { [12] = 0x6B6F6C4F, 0x53207261, 0x6E646F6D, 0x20706F6F };
static uint32_t gathered;                       /* rough count of unpredictable bits */
static bool generator;

static void stir(void) {
    uint32_t *x = pool;
#define QUARTER(a, b, c, d) \
    x[a] += x[b]; x[d] ^= x[a]; x[d] = x[d] << 16 | x[d] >> 16; \
    x[c] += x[d]; x[b] ^= x[c]; x[b] = x[b] << 12 | x[b] >> 20; \
    x[a] += x[b]; x[d] ^= x[a]; x[d] = x[d] << 8 | x[d] >> 24; \
    x[c] += x[d]; x[b] ^= x[c]; x[b] = x[b] << 7 | x[b] >> 25;
    for (int i = 0; i < 10; i++) {
        QUARTER(0, 4, 8, 12) QUARTER(1, 5, 9, 13) QUARTER(2, 6, 10, 14) QUARTER(3, 7, 11, 15)
        QUARTER(0, 5, 10, 15) QUARTER(1, 6, 11, 12) QUARTER(2, 7, 8, 13) QUARTER(3, 4, 9, 14)
    }
}

static bool from_cpu(uint32_t *v) {
    uint8_t ok = 0;
    for (int i = 0; i < 10 && !ok; i++) asm volatile("rdrand %0; setc %1" : "=r"(*v), "=qm"(ok) :: "cc");
    return ok;
}

/* From every interrupt. */
void random_event(uint32_t what) {
    static uint32_t at;
    uint32_t lo, hi;
    asm volatile("rdtsc" : "=a"(lo), "=d"(hi));
    pool[at & 7] ^= lo;
    pool[(at + 1) & 7] ^= hi ^ what << 16;
    at += 2;
    if (!(at & 7)) stir();
    if (gathered < 512) gathered++;             /* one bit for each: there are more */
}

bool random_ready(void) { return gathered >= 256; }

void random_bytes(void *to, size_t size) {
    uint8_t *out = to;
    while (size) {
        uint32_t f = irq_save(), v;
        for (int i = 0; generator && i < 8; i++) if (from_cpu(&v)) pool[i] ^= v;
        stir();
        size_t n = size < 32 ? size : 32;
        memcpy(out, pool, n);
        memset(pool, 0, 32);                    /* what was given out can't be found here later */
        stir();
        irq_restore(f);
        out += n;
        size -= n;
    }
}

uint32_t random_u32(void) { uint32_t v; random_bytes(&v, sizeof v); return v; }

void random_init(void) {
    uint32_t a = 1, b, c, d, v;
    asm volatile("cpuid" : "+a"(a), "=b"(b), "=c"(c), "=d"(d));
    generator = c >> 30 & 1;
    pool[0] ^= clock_epoch();
    for (int i = 0; generator && i < 8; i++) if (from_cpu(&v)) pool[i] ^= v, gathered += 32;
    stir();
}
