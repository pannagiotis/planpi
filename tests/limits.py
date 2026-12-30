# Runs in Plan Π: sizes so large that their arithmetic doesn't fit in 32 bits. Each must be
# refused, or work; and the data next to it must stay as it was.
import array, collections, io, struct, os, random, sys, itertools, re
import _mt, _re, ucollections

SIZES = [2**28, 2**28 + 1, 2**29, 2**30 - 1, 2**30, 2**30 + 1, 2**31 - 1, 2**31, 2**31 + 1, 2**32 - 16, 2**32 - 1, 2**32, 2**32 + 1, 2**33, 2**64 + 1, -1, -2, -2**30, -2**31, -2**32]
four = [1, 2, 3, 4]
buf = bytearray(16)
f = open("/limits.tmp", "w+")
f.write("some text")
state = random.Random(1)._state


def truncated(n):
    f.truncate(n)


def sio(n, whence=0):
    s = io.StringIO()
    s.write("abc")
    s.seek(n, whence)
    s.write("defg")


def bio(n):
    s = io.BytesIO(b"abc")
    s.seek(2**31 - 1)
    s.seek(n, 1)
    s.write(b"x" * 20)


TESTS = [
    lambda n: [0] * n, lambda n: four * n, lambda n: (1,) * n, lambda n: (1, 2, 3) * n, lambda n: "a" * n, lambda n: "abcde" * n, lambda n: b"ab" * n,
    lambda n: bytearray(4) * n, lambda n: array.array("i", four) * n, lambda n: array.array("d", [1]) * n, lambda n: collections.deque(four) * n if n < 0 else 0,
    lambda n: bytes(n), lambda n: bytearray(n), lambda n: ucollections.deque((1, 2), n), lambda n: collections.deque(four, n), lambda n: io.StringIO().read(n),
    lambda n: "a".center(n), lambda n: "a".ljust(n), lambda n: "a".rjust(n), lambda n: "1".zfill(n), lambda n: b"1".ljust(n), lambda n: "a\tb".expandtabs(n),
    lambda n: struct.calcsize("%di" % n), lambda n: struct.calcsize("%dd" % n), lambda n: struct.calcsize("%ds%ds" % (n, n)), lambda n: struct.pack("%ds" % n, b"abc"),
    lambda n: struct.pack("%dxi" % n, 1), lambda n: struct.pack("%di" % n, 1), lambda n: struct.unpack("%di" % n, buf), lambda n: struct.unpack("%ds" % n, buf),
    lambda n: struct.unpack_from("i", buf, n), lambda n: struct.pack_into("i", buf, n, 0x55555555), lambda n: struct.pack_into("8s", buf, n, b"12345678"),
    lambda n: struct.unpack("x" * 40 + "%dx" % n, buf), lambda n: (5).to_bytes(n, "little"), lambda n: (5).to_bytes(n, "big"),
    lambda n: "{:{}}".format(1, n) if n > 2**30 else 0, lambda n: "%.*f" % (n, 1.5), lambda n: round(1.5, n), lambda n: round(15, n),
    lambda n: "abc"[n:], lambda n: "abc"[:n], lambda n: four[n:], lambda n: four[-n:n], lambda n: four[::n], lambda n: four[n::n], lambda n: buf[n:n + 3], lambda n: four[n],
    lambda n: buf.insert(n, 1), lambda n: buf.pop(n), lambda n: four[:].insert(n, 1), lambda n: "abcabc".find("c", n), lambda n: "abcabc".find("c", 0, n), lambda n: "abc".count("a", n, n),
    lambda n: "a,b".split(",", n), lambda n: "aaa".replace("a", "bb", n), lambda n: memoryview(buf)[n:n], lambda n: memoryview(buf)[-n:], lambda n: chr(n),
    lambda n: range(n)[n - 1], lambda n: range(0, n, n), lambda n: list(range(n, n + 3)), lambda n: len(range(n)), lambda n: range(-n, n)[-1],
    lambda n: f.seek(n), lambda n: f.read(n), lambda n: f.readline(n), lambda n: f.seek(n, 1), lambda n: f.seek(n, 2), truncated,
    sio, lambda n: sio(n, 1), lambda n: sio(n, 2), bio, lambda n: random.getrandbits(n), lambda n: random.randrange(n), lambda n: random.randbytes(n),
    lambda n: _mt.bits(state, n), lambda n: _mt.below(state, n), lambda n: _re.cut("abc", n, n), lambda n: _re.cut("abc", 0, n), lambda n: _re.chars("abc", n), lambda n: _re.offset("abc", n),
    lambda n: re.compile("a").search("bab", n), lambda n: re.compile("a").search("bab", 0, n), lambda n: re.compile("a{%d}" % n), lambda n: re.sub("a", "b", "aaa", count=n),
    lambda n: list(itertools.islice(four, n)), lambda n: list(itertools.repeat(1, n)) if n < 9 else 0, lambda n: four.index(3, n), lambda n: 1 >> n, lambda n: 1 << n if n < 9 else 0,
    lambda n: sys.setrecursionlimit(n), lambda n: int("1", n), lambda n: enumerate(four, n), lambda n: list(zip(range(n, n + 2), "ab")), lambda n: input.__class__,
    lambda n: "%*d" % (n, 1) if n > 2**31 else 0, lambda n: slice(n, n, n).indices(5), lambda n: slice(1).indices(n), lambda n: __import__("time").localtime(n), lambda n: hash(n),
]


def neighbours():
    return [bytearray(b"\xa5" * 64), [7] * 40, "xyz" * 20, {1: 2, "k": [3]}, (4, 5, 6), array.array("i", range(30))]


kept = [neighbours() for _ in range(20)]
good = repr(neighbours())
refused = worked = 0
bad = []
for number, test in enumerate(TESTS):
    for n in SIZES:
        try:
            test(n)
            worked += 1
        except (MemoryError, OverflowError, ValueError, IndexError, OSError, struct.error, TypeError):
            refused += 1
        if len(buf) != 16:
            buf = bytearray(16)
    if any(repr(k) != good for k in kept):
        bad.append(number)
        kept = [neighbours() for _ in range(20)]
f.close()
os.remove("/limits.tmp")
print("LIMITS", "damaged by " + str(bad) if bad else "ok", len(TESTS), refused > 500, worked > 300)
