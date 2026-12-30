"""Properties of characters, and their normal forms. Without their names: those would be a megabyte."""
import struct
from array import array
from bisect import bisect_right


def _load():
    with open(__file__.rsplit("/", 1)[0] + "/unicodedata.bin", "rb") as f:
        parts = [f.read(n) for n in struct.unpack("<11I", f.read(44))]
    return [eval(parts[0])] + [array(kind, p) for kind, p in zip("IHIHIIIiHB", parts[1:])]


(unidata_version, _kinds, _tags), _starts, _which, _codes, _at, _pool, _single, _numbers, _first, _second, _digits = _load()
_none = object()
_pairs = None


class _Old:                                         # ucd_3_2_0, for the names of computers
    unidata_version = "3.2.0"

    def __getattr__(self, name):
        return globals()[name]


ucd_3_2_0 = _Old()


def _properties(c):
    return _kinds[_which[bisect_right(_starts, ord(c)) - 1]]


def category(c):
    return _properties(c)[0]


def bidirectional(c):
    return _properties(c)[1]


def east_asian_width(c):
    return _properties(c)[2]


def combining(c):
    return _properties(c)[3]


def mirrored(c):
    return _properties(c)[4]


def _find(table, code):
    i = bisect_right(table, code) - 1
    return i if i >= 0 and table[i] == code else -1


def _made_of(code):
    """(sort, codes) of what a character is made of, or None"""
    i = _find(_codes, code)
    if i < 0:
        return None
    at = _at[i]
    head = _pool[at]
    return _tags[head >> 24], _pool[at + 1:at + 1 + (head & 0xffffff)]


def decomposition(c):
    d = _made_of(ord(c))
    return "" if d is None else (d[0] + " " if d[0] else "") + " ".join(["%04X" % n for n in d[1]])


def _number(c, need, default, what):
    i = _find(_numbers, ord(c))
    if i >= 0 and _digits[i] & need == need:
        return _first[i] if need else _first[i] / _second[i]
    if default is _none:
        raise ValueError("not a " + what)
    return default


def decimal(c, default=_none):
    return _number(c, 2, default, "decimal")


def digit(c, default=_none):
    return _number(c, 1, default, "digit")


def numeric(c, default=_none):
    return _number(c, 0, default, "numeric character")


def name(c, default=_none):
    if default is _none:
        raise ValueError("no such name: Plan Π doesn't have the names of characters")
    return default


def lookup(name):
    raise KeyError("undefined character name '%s': Plan Π doesn't have the names of characters" % name)


def _apart(code, compatible, out):
    if 0xAC00 <= code < 0xD7A4:                     # Hangul is put together by a rule
        s = code - 0xAC00
        out.append(0x1100 + s // 588)
        out.append(0x1161 + s % 588 // 28)
        if s % 28:
            out.append(0x11A7 + s % 28)
        return
    d = _made_of(code)
    if d is None or d[0] and not compatible:
        out.append(code)
    else:
        for c in d[1]:
            _apart(c, compatible, out)


def _together(codes):
    global _pairs
    if _pairs is None:
        _pairs = {}
        for i, code in enumerate(_codes):
            at = _at[i]
            if _pool[at] == 2 and _find(_single, code) < 0:
                _pairs[_pool[at + 1] << 21 | _pool[at + 2]] = code
    out, start, last = [], -1, 0                    # start: the last character that others can join
    for code in codes:
        order = combining(chr(code))
        if start >= 0 and (last < order or last == 0 and start == len(out) - 1):
            a = out[start]
            if 0x1100 <= a < 0x1113 and 0x1161 <= code < 0x1176:
                new = 0xAC00 + ((a - 0x1100) * 21 + code - 0x1161) * 28
            elif 0xAC00 <= a < 0xD7A4 and (a - 0xAC00) % 28 == 0 and 0x11A7 < code < 0x11C3:
                new = a + code - 0x11A7
            else:
                new = _pairs.get(a << 21 | code)
            if new:
                out[start] = new
                continue
        if order == 0:
            start = len(out)
        last = order
        out.append(code)
    return out


def normalize(form, text):
    if form not in ("NFC", "NFD", "NFKC", "NFKD"):
        raise ValueError("invalid normalization form")
    if text.isascii():
        return text
    codes = []
    for c in text:
        _apart(ord(c), "K" in form, codes)
    marks = []                                      # those of one letter in their order
    out = []
    for code in codes + [None]:
        order = 0 if code is None else combining(chr(code))
        if order:
            marks.append((order, len(marks), code))
            continue
        if marks:
            out += [m[2] for m in sorted(marks)]
            marks = []
        if code is not None:
            out.append(code)
    if form[-1] == "C":
        out = _together(out)
    return "".join([chr(c) for c in out])


def is_normalized(form, text):
    return normalize(form, text) == text
