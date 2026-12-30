# Plan Π: json as in CPython, on top of the smaller built-in module.
import re
import ujson

_number = re.compile(r"-?(0|[1-9][0-9]*)(\.[0-9]+)?([eE][-+]?[0-9]+)?")
_other = re.compile(r"[^\x00-\x7f]")
_escapes = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}


class JSONDecodeError(ValueError):
    def __init__(self, msg, doc, pos):
        self.msg = msg
        self.doc = doc
        self.pos = pos
        self.lineno = doc.count("\n", 0, pos) + 1
        self.colno = pos - doc.rfind("\n", 0, pos)
        super().__init__("%s: line %d column %d (char %d)" % (msg, self.lineno, self.colno, pos))


def _unicode(m):
    c = ord(m.group())
    if c < 0x10000:
        return "\\u%04x" % c
    c -= 0x10000
    return "\\u%04x\\u%04x" % (0xD800 | c >> 10, 0xDC00 | c & 0x3FF)


class JSONEncoder:
    def __init__(self, *, skipkeys=False, ensure_ascii=True, check_circular=True, allow_nan=True, sort_keys=False,
                 indent=None, separators=None, default=None):
        self.skipkeys = skipkeys
        self.ensure_ascii = ensure_ascii
        self.allow_nan = allow_nan
        self.sort_keys = sort_keys
        self.indent = " " * indent if isinstance(indent, int) else indent
        if separators is None:
            separators = (", " if indent is None else ",", ": ")
        self.item_separator, self.key_separator = separators
        if default is not None:
            self.default = default

    def default(self, o):
        raise TypeError("Object of type %s is not JSON serializable" % type(o).__name__)

    def _str(self, s):
        out = ujson.dumps(s)
        if "\\u" in out:  # the built-in module has no short form for these two
            out = out.replace("\\u0008", "\\b").replace("\\u000c", "\\f")
        if self.ensure_ascii and len(out.encode()) != len(out):
            out = _other.sub(_unicode, out)
        return out

    def _float(self, x):
        if x - x == 0:
            return repr(x)
        if not self.allow_nan:
            raise ValueError("Out of range float values are not JSON compliant: " + repr(x))
        return "NaN" if x != x else "Infinity" if x > 0 else "-Infinity"

    def _write(self, o, out, active, depth):
        if isinstance(o, str):
            out.append(self._str(o))
        elif o is None:
            out.append("null")
        elif o is True:
            out.append("true")
        elif o is False:
            out.append("false")
        elif isinstance(o, int):
            out.append(str(int(o)))
        elif isinstance(o, float):
            out.append(self._float(o))
        else:
            if id(o) in active:
                raise ValueError("Circular reference detected")
            active.add(id(o))
            if isinstance(o, (list, tuple)):
                self._items(o, None, "[", "]", out, active, depth)
            elif isinstance(o, dict):
                self._items(sorted(o) if self.sort_keys else o, o, "{", "}", out, active, depth)
            else:
                self._write(self.default(o), out, active, depth)
            active.remove(id(o))

    def _items(self, items, d, start, end, out, active, depth):
        out.append(start)
        newline = "" if self.indent is None else "\n" + self.indent * (depth + 1)
        first = True
        for x in items:
            if d is not None:
                key = x
                x = d[key]
                if not isinstance(key, str):
                    if key is None or isinstance(key, (int, float)):
                        parts = []
                        self._write(key, parts, active, 0)
                        key = parts[0]
                    elif self.skipkeys:
                        continue
                    else:
                        raise TypeError("keys must be str, int, float, bool or None, not " + type(key).__name__)
            if not first:
                out.append(self.item_separator)
            first = False
            out.append(newline)
            if d is not None:
                out.append(self._str(key))
                out.append(self.key_separator)
            self._write(x, out, active, depth + 1)
        if not first and newline:
            out.append("\n" + self.indent * depth)
        out.append(end)

    def encode(self, o):
        out = []
        self._write(o, out, set(), 0)
        return "".join(out)

    def iterencode(self, o):
        yield self.encode(o)


class JSONDecoder:
    def __init__(self, *, object_hook=None, parse_float=None, parse_int=None, parse_constant=None, strict=True,
                 object_pairs_hook=None):
        self.object_hook = object_hook
        self.parse_float = parse_float or float
        self.parse_int = parse_int or int
        self.parse_constant = parse_constant or float
        self.object_pairs_hook = object_pairs_hook

    def _skip(self, s, i):
        while i < len(s) and s[i] in " \t\n\r":
            i += 1
        return i

    # The list t holds the characters of s: indexing it is fast in any case.
    def _string(self, s, t, i):
        begin = i - 1
        out = []
        n = len(t)
        start = i
        while True:
            if i >= n:
                raise JSONDecodeError("Unterminated string starting at", s, begin)
            c = t[i]
            if c == '"':
                out.append("".join(t[start:i]))
                return "".join(out), i + 1
            if c < " ":
                raise JSONDecodeError("Invalid control character at", s, i)
            if c != "\\":
                i += 1
                continue
            out.append("".join(t[start:i]))
            c = t[i + 1] if i + 1 < n else ""
            if c == "u":
                code = self._hex(s, t, i + 2)
                i += 6
                if 0xD800 <= code < 0xDC00 and t[i:i + 2] == ["\\", "u"]:
                    low = self._hex(s, t, i + 2)
                    if 0xDC00 <= low < 0xE000:
                        code = 0x10000 + ((code - 0xD800) << 10 | low - 0xDC00)
                        i += 6
                out.append(chr(code))
            elif c in _escapes:
                out.append(_escapes[c])
                i += 2
            elif not c:
                raise JSONDecodeError("Unterminated string starting at", s, begin)
            else:
                raise JSONDecodeError("Invalid \\escape", s, i)
            start = i

    def _hex(self, s, t, i):
        h = "".join(t[i:i + 4])
        if len(h) != 4 or any(c not in "0123456789abcdefABCDEF" for c in h):
            raise JSONDecodeError("Invalid \\uXXXX escape", s, i - 1)
        return int(h, 16)

    def _value(self, s, t, i):
        c = t[i] if i < len(t) else ""
        if c == '"':
            return self._string(s, t, i + 1)
        if c == "{":
            return self._object(s, t, self._skip(t, i + 1))
        if c == "[":
            out = []
            i = self._skip(t, i + 1)
            if i < len(t) and t[i] == "]":
                return out, i + 1
            while True:
                x, i = self._value(s, t, i)
                out.append(x)
                i = self._skip(t, i)
                c = t[i] if i < len(t) else ""
                if c == "]":
                    return out, i + 1
                if c != ",":
                    raise JSONDecodeError("Expecting ',' delimiter", s, i)
                comma = i
                i = self._skip(t, i + 1)
                if i < len(t) and t[i] == "]":
                    raise JSONDecodeError("Illegal trailing comma before end of array", s, comma)
        for word, value in (("null", None), ("true", True), ("false", False)):
            if c == word[0] and "".join(t[i:i + len(word)]) == word:
                return value, i + len(word)
        j = i
        while j < len(t) and t[j] in "+-.0123456789eE":
            j += 1
        m = _number.match("".join(t[i:j]))
        if m:
            text = m.group()
            isint = m.group(2) is None and m.group(3) is None
            return (self.parse_int if isint else self.parse_float)(text), i + len(text)
        for word in ("NaN", "Infinity", "-Infinity"):
            if "".join(t[i:i + len(word)]) == word:
                return self.parse_constant(word), i + len(word)
        raise JSONDecodeError("Expecting value", s, i)

    def _object(self, s, t, i):
        pairs = []
        c = t[i] if i < len(t) else ""
        if c == "}":
            i += 1
        else:
            while True:
                if c != '"':
                    raise JSONDecodeError("Expecting property name enclosed in double quotes", s, i)
                key, i = self._string(s, t, i + 1)
                i = self._skip(t, i)
                if i >= len(t) or t[i] != ":":
                    raise JSONDecodeError("Expecting ':' delimiter", s, i)
                x, i = self._value(s, t, self._skip(t, i + 1))
                pairs.append((key, x))
                i = self._skip(t, i)
                c = t[i] if i < len(t) else ""
                if c == "}":
                    i += 1
                    break
                if c != ",":
                    raise JSONDecodeError("Expecting ',' delimiter", s, i)
                comma = i
                i = self._skip(t, i + 1)
                c = t[i] if i < len(t) else ""
                if c == "}":
                    raise JSONDecodeError("Illegal trailing comma before end of object", s, comma)
        if self.object_pairs_hook:
            return self.object_pairs_hook(pairs), i
        d = dict(pairs)
        return (self.object_hook(d) if self.object_hook else d), i

    def raw_decode(self, s, i=0):
        return self._value(s, list(s), i)

    def decode(self, s):
        t = list(s)
        x, i = self._value(s, t, self._skip(t, 0))
        i = self._skip(t, i)
        if i != len(t):
            raise JSONDecodeError("Extra data", s, i)
        return x


def dumps(obj, *, cls=None, **kw):
    return (cls or JSONEncoder)(**kw).encode(obj)


def dump(obj, fp, **kw):
    fp.write(dumps(obj, **kw))


def loads(s, *, cls=None, **kw):
    if isinstance(s, (bytes, bytearray)):
        s = bytes(s).decode()
    elif not isinstance(s, str):
        raise TypeError("the JSON object must be str, bytes or bytearray, not " + type(s).__name__)
    return (cls or JSONDecoder)(**kw).decode(s)


def load(fp, **kw):
    return loads(fp.read(), **kw)
