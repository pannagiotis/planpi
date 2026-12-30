#!/bin/sh
# Damaged keyboard layouts and settings. See keyboard.c. Usage: keyboard.sh [ROUNDS=20000]
set -e
cd "$(dirname "$0")/../.."
out=build/host-keyboard
rm -rf $out && mkdir -p $out
cat src/keyboard.c src/utf8.c > $out/keyboard_under_test.c
cp tests/host/keyboard.c $out/test.c
sed -e 's/uint32_t f; asm volatile("pushf.*return f;/return 0;/' -e 's/asm volatile("push %0; popf".*/(void)f; }/' \
    -e 's/^void strlcpy.*/#include <string.h>\n#define strlcpy planpi_strlcpy\nvoid planpi_strlcpy(char *d, const char *s, size_t cap);/' \
    -e 's/^static inline.*\(outb\|inb\)(.*/uint8_t inb(uint16_t p); void outb(uint16_t p, uint8_t v);/' -e '/^static inline.*outw(/d' src/kernel.h > $out/kernel.h
gcc -g -O1 -w -DHOST -fsanitize=address,undefined -fno-sanitize-recover=undefined -I $out -o $out/keyboard $out/test.c
ASAN_OPTIONS=detect_leaks=1 $out/keyboard "${1:-20000}" root/lib/keyboards/*
