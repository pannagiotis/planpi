#!/bin/sh
# Compares the pictures that src/python/image.c makes with Pillow's, then feeds it damaged
# ones with all memory checkers on. SECONDS_EACH: how long.
set -e
cd "$(dirname "$0")/../.."
out=build/host/image
mkdir -p $out/corpus
m=third_party/micropython
src="src/python/image.c src/python/webp.c src/python/svg.c tests/host/image.c $m/lib/uzlib/tinflate.c $m/lib/uzlib/header.c $m/lib/uzlib/adler32.c $m/lib/uzlib/crc32.c"
flags="-g -O1 -fwrapv -w -I src/python -I $m -I build/host -fsanitize=address,undefined -fno-sanitize-recover=undefined"
clang $flags -DSHOW $src -o $out/show
python3 -I tests/host/image.py $out
clang $flags -fsanitize=fuzzer $src -o $out/fuzz
$out/fuzz -max_total_time="${SECONDS_EACH:-60}" -max_len=20000 -jobs=0 -rss_limit_mb=1024 -timeout=20 -artifact_prefix=$out/ $out/corpus 2>&1 | tail -3
