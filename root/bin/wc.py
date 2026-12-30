"""wc [-lwcm] [files]        counts lines, words and bytes
-l: only lines   -w: only words   -c: only bytes   -m: only characters"""
import sys

from command import Command, pieces

c = Command(__doc__, "lwcm")


def show(counts, name):
    lines, words, size, characters = counts
    chosen = [n for flag, n in ((c.l, lines), (c.w, words), (c.c, size), (c.m, characters)) if flag]
    print(" ".join(f"{n:7}" for n in chosen or (lines, words, size)), name)


total = [0, 0, 0, 0]
for name, f in c.inputs(c.names):
    counts, in_word = [0, 0, 0, 0], False
    for data in pieces(f):
        words = data.split()
        counts[0] += data.count(b"\n")
        counts[1] += len(words) - (in_word and not data[:1].isspace())
        counts[2] += len(data)
        counts[3] += sum(1 for b in data if b & 0xC0 != 0x80) if c.m else 0
        in_word = not data[-1:].isspace()
    show(counts, "" if name == "-" else name)
    total = [a + b for a, b in zip(total, counts)]
if len(c.names) > 1:
    show(total, "total")
c.end()
