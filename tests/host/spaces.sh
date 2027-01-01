#!/bin/sh
# Random spaces, right and wrong ones, with memory checkers. See spaces.c. Usage: spaces.sh [ROUNDS=100000 [SEED]]
set -e
cd "$(dirname "$0")/../.."
out=build/host-spaces
rm -rf $out && mkdir -p $out
cp tests/host/nodisk.c src/blocks.c src/snapshots.c src/fs.c src/path.c src/spaces.c src/node.h $out/
cp tests/host/spaces.c $out/test.c
sed -e 's/uint32_t f; asm volatile("pushf.*return f;/return 0;/' -e 's/asm volatile("push %0; popf".*/(void)f; }/' \
    -e 's/^void strlcpy.*/#include <string.h>\n#define strlcpy planpi_strlcpy\nvoid planpi_strlcpy(char *d, const char *s, size_t cap);/' \
    -e '/^static inline.*\(outb\|outw\|outl\|inb\|inw\|inl\)(/d' src/kernel.h > $out/kernel.h
gcc -g -O1 -w -DHOST -Dkvsnprintf=vsnprintf -Dksnprintf=snprintf -fsanitize=address,undefined \
    -fno-sanitize-recover=undefined -I $out -o $out/spaces $out/test.c $out/fs.c $out/path.c $out/spaces.c $out/blocks.c $out/snapshots.c $out/nodisk.c
$out/spaces "${1:-100000}" "${2:-1}"
