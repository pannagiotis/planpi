"""Pages in other encodings than UTF-8."""

GREEK = "\u2018\u2019\u00a3\u20ac\u20af\u00a6\u00a7\u00a8\u00a9\u037a\u00ab\u00ac\u00ad\ufffd\u2015\u00b0\u00b1\u00b2\u00b3\u0384\u0385\u0386\u00b7\u0388\u0389\u038a\u00bb\u038c\u00bd\u038e\u038f"


def to_utf8(data, charset):
    """The bytes of a page in UTF-8."""
    if data[:3] == b"\xef\xbb\xbf":
        return data[3:]
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        charset = "utf-16"
    if not charset:                                 # <meta charset="..."> near the start
        head = data[:2048].lower()
        i = head.find(b"charset=")
        if i >= 0:
            charset = head[i + 8:i + 40].strip(b"\"' ").split(b'"')[0].split(b"'")[0].split(b">")[0].split(b" ")[0].split(b";")[0].decode("latin-1")
    charset = (charset or "utf-8").lower()
    if charset in ("utf-8", "utf8", "us-ascii", "ascii"):
        return data
    if charset in ("iso-8859-7", "windows-1253", "greek", "cp1253"):
        greek = {b: chr(0x390 + b - 0xC0) for b in range(0xC0, 0xFF)}
        greek.update({0xA1 + i: c for i, c in enumerate(GREEK)})
        if "1253" in charset:
            greek.update({0xA1: "\u0385", 0xA2: "\u0386", 0xA4: "\u00a4", 0xA5: "\u00a5", 0xB5: "\u00b5", 0xB6: "\u00b6", 0xAE: "\u00ae"})
    else:
        greek = None
    if charset in ("utf-16", "utf-16le", "utf-16be"):
        big = data[:2] == b"\xfe\xff" or charset == "utf-16be"
        return "".join(chr(data[i + 1 - big] << 8 | data[i + big]) if data[i + 1 - big] & 0xF8 != 0xD8 else "\ufffd" for i in range(0, len(data) - 1, 2)).encode()
    from html import _windows
    table = [chr(b) for b in range(256)]
    for b, code in _windows.items():
        table[b] = chr(code)
    if greek:
        for b, c in greek.items():
            table[b] = c
    elif charset not in ("iso-8859-1", "latin-1", "latin1", "windows-1252", "cp1252", "iso-8859-15"):
        return data                                 # not known: most likely wrong anyway
    table = [c.encode() for c in table]
    out, start = [], 0
    for i, b in enumerate(data):
        if b >= 128:
            out.append(data[start:i])
            out.append(table[b])
            start = i + 1
    out.append(data[start:])
    return b"".join(out)
