#!/bin/sh
# The text console in all sizes. See console.c. Usage: console.sh [ROUNDS=20000]
set -e
cd "$(dirname "$0")/../.."
out=build/host-console
rm -rf $out && mkdir -p $out
sed -e 's/(uint16_t \*)0xB8000/0/' -e 's/^static volatile uint16_t \*const vga.*/#define vga text_screen/' -e 's/(volatile uint8_t \*)0xA0000/(volatile uint8_t *)font_memory/' src/console.c > $out/console_under_test.c
cp src/utf8.c $out/
cp tests/host/console.c $out/test.c
sed -e 's/uint32_t f; asm volatile("pushf.*return f;/return 0;/' -e 's/asm volatile("push %0; popf".*/(void)f; }/' \
    -e 's/^void strlcpy.*/#include <string.h>\n#define strlcpy planpi_strlcpy\nstatic inline void planpi_strlcpy(char *d, const char *s, size_t cap) { size_t n = strlen(s); if (n >= cap) n = cap - 1; memcpy(d, s, n); d[n] = 0; }/' \
    -e 's/^static inline.*\(outb\|inb\)(.*/uint8_t inb(uint16_t p); void outb(uint16_t p, uint8_t v);/' -e '/^static inline.*outw(/d' src/kernel.h > $out/kernel.h
gcc -g -O1 -w -DHOST -fsanitize=address,undefined -fno-sanitize-recover=undefined -include stdint.h -I $out -o $out/console $out/test.c $out/utf8.c
ASAN_OPTIONS=detect_leaks=1 $out/console "${1:-20000}"
