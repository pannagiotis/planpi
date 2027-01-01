#!/bin/sh
# Power failures and damage on a simulated disk. See store.c. Usage: store.sh [ROUNDS=600 [SEED]]
set -e
cd "$(dirname "$0")/../.."
out=build/host-store
rm -rf $out && mkdir -p $out
cp src/fs.c src/store.c src/blocks.c src/snapshots.c src/node.h $out/
cp tests/host/store.c $out/test.c
sed -e 's/uint32_t f; asm volatile("pushf.*return f;/return 0;/' -e 's/asm volatile("push %0; popf".*/(void)f; }/' \
    -e 's/^void strlcpy.*/#include <string.h>\n#define strlcpy planpi_strlcpy\nvoid planpi_strlcpy(char *d, const char *s, size_t cap);/' \
    -e '/^static inline.*\(outb\|outw\|outl\|inb\|inw\|inl\)(/d' src/kernel.h > $out/kernel.h
gcc -g -O1 -w -DHOST -DHALF_LEAST=2048 -Dkvsnprintf=vsnprintf -Dksnprintf=snprintf -fsanitize=address,undefined \
    -fno-sanitize-recover=undefined -I $out -o $out/store $out/test.c $out/fs.c $out/store.c $out/blocks.c $out/snapshots.c
export ASAN_OPTIONS=detect_leaks=0
[ "$3" = damage ] || $out/store "${1:-600}" "${2:-1}"
$out/store "${1:-600}" "${2:-1}" damage
