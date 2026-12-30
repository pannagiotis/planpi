"""
General functions for HTML manipulation.
"""


_escape_map = {ord("&"): "&amp;", ord("<"): "&lt;", ord(">"): "&gt;"}
_escape_map_full = {
    ord("&"): "&amp;",
    ord("<"): "&lt;",
    ord(">"): "&gt;",
    ord('"'): "&quot;",
    ord("'"): "&#x27;",
}

# NB: this is a candidate for a bytes/string polymorphic interface


def escape(s, quote=True):
    """
    Replace special characters "&", "<" and ">" to HTML-safe sequences.
    If the optional flag quote is true (the default), the quotation mark
    characters, both double quote (") and single quote (') characters are also
    translated.
    """
    import string

    if quote:
        return string.translate(s, _escape_map_full)
    return string.translate(s, _escape_map)


_windows = {128: 8364, 130: 8218, 131: 402, 132: 8222, 133: 8230, 134: 8224, 135: 8225, 136: 710, 137: 8240, 138: 352, 139: 8249, 140: 338,
            142: 381, 145: 8216, 146: 8217, 147: 8220, 148: 8221, 149: 8226, 150: 8211, 151: 8212, 152: 732, 153: 8482, 154: 353, 155: 8250,
            156: 339, 158: 382, 159: 376}


def _replace_charref(match):
    return unescape("&" + match.group(1))


def unescape(s, _attribute=False):
    """The opposite of escape, for all named and numbered characters."""
    if "&" not in s:
        return s
    from .entities import name2codepoint

    parts = s.split("&")
    out = [parts[0]]
    for part in parts[1:]:
        name, semicolon, rest = part.partition(";")
        code = None
        if name[:1] == "#":
            hexadecimal = name[1:2] in ("x", "X")
            digits = name[2:] if hexadecimal else name[1:]
            n = 0
            while n < len(digits) and (digits[n].isdigit() or hexadecimal and digits[n] in "abcdefABCDEF"):
                n += 1
            if n:
                code = int(digits[:n], 16 if hexadecimal else 10) if n < 9 else 0xFFFD
                code = _windows.get(code, code)
                if code == 0 or code > 0x10FFFF or 0xD800 <= code < 0xE000:
                    code = 0xFFFD
                if n < len(digits):
                    rest = digits[n:] + semicolon + rest
        elif semicolon and len(name) < 12:
            code = name2codepoint.get(name)
        if code is None and name[:1] != "#":    # &amp without ; is allowed for the old ones
            for n in range(min(len(part), 6), 1, -1):
                old = name2codepoint.get(part[:n], 0)
                if 160 <= old < 256 or old in (34, 38, 60, 62):
                    after = part[n:n + 1]
                    if not _attribute or not (after == "=" or after.isalpha() or after.isdigit()):      # in ?a=1&copy=2 it isn't meant
                        code, rest = old, part[n:]
                    break
        out.append("&" + part if code is None else chr(code) + rest)
    return "".join(out)
