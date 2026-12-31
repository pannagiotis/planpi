#!/bin/sh
# Builds Plan Π's Python for this computer, with the address and undefined-behaviour
# checkers: every memory error stops the program with a report. Result: build/host/python
set -e
rm -f "$(dirname "$0")/../../build/host/python"      # never test an old one after a failed build
cd "$(dirname "$0")/../.."
out=$PWD/build/host
mkdir -p "$out/src/python" "$out/third_party"
cp -u src/python/*.c src/python/*.h src/python/*.inc "$out/src/python/"
cp -u tests/host/nodisk.c src/blocks.c src/fs.c src/path.c src/utf8.c src/program.h src/draw.c src/stream.c src/limits.c src/spaces.c src/node.h src/font.S src/font.bin "$out/src/"
sed -e 's/uint32_t f; asm volatile("pushf.*return f;/return 0;/' -e 's/asm volatile("push %0; popf".*/(void)f; }/' \
    -e 's/^void strlcpy.*/#include <string.h>\n#define strlcpy planpi_strlcpy\nvoid planpi_strlcpy(char *d, const char *s, size_t cap);/'     -e '/^static inline.*\(outb\|outw\|outl\|inb\|inw\|inl\)(/d' src/kernel.h > "$out/kernel.h.new"
cmp -s "$out/kernel.h.new" "$out/src/kernel.h" || mv "$out/kernel.h.new" "$out/src/kernel.h"
cp -u tests/host/host.c "$out/src/python/"
sed -e 's/^#pragma once/&\n#define PLANPI_HOST 1/' src/python/mpconfigport.h > "$out/config.new"
cat >> "$out/config.new" <<'END'
/* Every object is a separate malloc(), so that the checker knows its size. */
#undef MICROPY_ENABLE_GC
#define MICROPY_ENABLE_GC (0)
#undef MICROPY_GC_SPLIT_HEAP
#undef MICROPY_GC_SPLIT_HEAP_AUTO
#undef MICROPY_ENABLE_FINALISER
#define MICROPY_ENABLE_FINALISER (0)
#define MICROPY_PY_GC (0)
#define MICROPY_PY_WEAKREF (0)
#define MICROPY_NLR_SETJMP (1)
void *host_malloc(size_t n);
END
cmp -s "$out/config.new" "$out/src/python/mpconfigport.h" || mv "$out/config.new" "$out/src/python/mpconfigport.h"
ln -sfn "$PWD/third_party/micropython" "$out/third_party/micropython"
ln -sfn "$PWD/third_party/mbedtls" "$out/third_party/mbedtls"
ln -sfn "$PWD/third_party/tweetnacl" "$out/third_party/tweetnacl"
ln -sfn "$PWD/third_party/quickjs" "$out/third_party/quickjs"
sed -e 's/-m32 -march=pentium4 -mfpmath=sse//' -e 's/-O2/-O1/' -e 's/-DNDEBUG//' \
    -e 's/-ffreestanding -nostdinc -I libc -isystem $(GCC_INC)/$(HOSTFLAGS)/' -e 's/-I js\/libc//' -e 's/support\.c/host.c/' \
    -e 's/^SRC_C = /SRC_C = ..\/fs.c ..\/blocks.c ..\/nodisk.c ..\/path.c ..\/draw.c ..\/stream.c ..\/limits.c ..\/spaces.c ..\/utf8.c /' -e 's/-Werror/-Wno-error/' \
    -e 's/$(SRC_LIB_LIBM_DBL_C) $(SRC_LIB_LIBM_DBL_SQRT_SW_C)//' src/python/Makefile > "$out/src/python/Makefile"
cd "$out/src/python"
make -s -j8 BUILD="$out/obj" HOSTFLAGS="-DHOST -D_GNU_SOURCE -Dkvsnprintf=vsnprintf -Dksnprintf=snprintf \
    -fsanitize=address,undefined -fno-sanitize=alignment,shift,signed-integer-overflow,pointer-overflow,null,nonnull-attribute -fno-sanitize-recover=undefined -fno-omit-frame-pointer -w" 2>&1 | grep -E "error|undefined|\*\*\*" && exit 1
gcc -no-pie -fsanitize=address,undefined -o "$out/python" -Wl,--whole-archive "$out/obj/libpython.a" -Wl,--no-whole-archive -x assembler -I "$out" "$out/src/font.S" -x none -lm
