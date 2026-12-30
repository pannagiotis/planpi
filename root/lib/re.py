# Plan Π: regular expressions as in CPython. This file turns a pattern into code
# for the matcher, which is the built-in module _re (src/python/modre.c).
import _re
from array import array

A = ASCII = 256
I = IGNORECASE = 2
L = LOCALE = 4
M = MULTILINE = 8
S = DOTALL = 16
U = UNICODE = 32
X = VERBOSE = 64
NOFLAG = 0

_MATCH, _CHAR, _CHAR_I, _ANY, _ALL, _SET, _JUMP, _SPLIT, _START, _END, _AT, _BACK, _LOOK, _REPEAT, _INIT, _LOOP, _ENTER, _IF = range(18)
_FLAGS = {"a": A, "i": I, "L": L, "m": M, "s": S, "u": U, "x": X}
_ESCAPES = {"n": 10, "t": 9, "r": 13, "f": 12, "v": 11, "a": 7}
_DIGITS = "0123456789"


class PatternError(Exception):
    def __init__(self, msg, pattern=None, pos=None):
        self.msg = msg
        self.pattern = pattern
        self.pos = pos
        super().__init__(msg if pos is None else "%s at position %d" % (msg, pos))


error = PatternError


class _Parser:
    def __init__(self, pattern, flags):
        self.isbytes = not isinstance(pattern, str)
        self.pattern = pattern
        self.src = "".join(chr(c) for c in pattern) if self.isbytes else pattern
        # A list, because indexing a str with non-ASCII characters is slow.
        self.p = list(self.src)
        self.i = 0
        self.flags = flags
        self.names = {}
        self.ngroups = 1
        self.open = []
        self.loops = 0
        # The least and the most characters (-1: no limit) that the part just
        # parsed can match; set by item, sequence and alternatives.
        self.width = 0, 0

    def error(self, msg, pos=None):
        raise error(msg, self.pattern, self.i if pos is None else pos)

    def peek(self):
        return self.p[self.i] if self.i < len(self.p) else ""

    def next(self):
        c = self.peek()
        self.i += 1
        return c

    def accept(self, s):
        if "".join(self.p[self.i:self.i + len(s)]) == s:
            self.i += len(s)
            return True
        return False

    def until(self, end, what):
        start = self.i
        s = ""
        while True:
            c = self.next()
            if not c:
                self.error("missing " + end + ", unterminated name", start)
            if c == end:
                break
            s += c
        if not s:
            self.error("missing " + what, start)
        return s

    def parse(self):
        while self.accept("(?"):  # flags for the whole pattern
            j = self.i
            f = 0
            while self.peek() and self.peek() in "aiLmsux":
                f |= _FLAGS[self.next()]
            if f and self.accept(")"):
                self.flags |= f
            else:
                self.i = j - 2
                break
        if self.flags & L and not self.isbytes:
            self.error("cannot use LOCALE flag with a str pattern")
        code = self.alternatives(self.flags)
        if self.i < len(self.p):
            self.error("unbalanced parenthesis")
        loops = 2 * self.ngroups + 1
        # Loop registers are numbered from the end of the groups.
        out = [loops + 2 * self.loops, self.ngroups] + code + [_MATCH]
        i = 2
        while i < len(out):
            op = out[i]
            if op in (_INIT, _LOOP, _ENTER):
                out[i + 1] = loops + 2 * out[i + 1]
            i += self.size(out, i)
        if not self.isbytes:
            self.flags |= 0 if self.flags & A else U
        return array("i", out)

    def size(self, code, i):
        op = code[i]
        if op == _SET:
            return 3 + 2 * code[i + 2]
        if op == _REPEAT:
            return 4
        return (1, 2, 2, 1, 1, 0, 2, 3, 2, 2, 2, 3, 4, 0, 2, 6, 2, 3)[op]

    def alternatives(self, flags):
        branches = [self.sequence(flags)]
        width = self.width
        while self.accept("|"):
            branches.append(self.sequence(flags))
            width = self.either(width)
        self.width = width
        code = branches.pop()
        while branches:
            b = branches.pop()
            code = [_SPLIT, len(b) + 2, 0] + b + [_JUMP, len(code)] + code
        return code

    def either(self, w):
        lo, hi = self.width
        return min(lo, w[0]), -1 if hi < 0 or w[1] < 0 else max(hi, w[1])

    def sequence(self, flags):
        code = []
        least = most = 0
        while True:
            c = self.peek()
            if not c or c == "|" or c == ")":
                self.width = least, most
                return code
            if flags & X:
                if c in " \t\n\r\f\v":
                    self.i += 1
                    continue
                if c == "#":
                    while self.peek() and self.next() != "\n":
                        pass
                    continue
            start = self.i
            self.width = 1, 1
            item = self.item(flags)
            if item is None:
                continue
            while flags & X and self.peek() and self.peek() in " \t\n\r\f\v":
                self.i += 1
            at = self.i
            q = self.quantifier()
            a, b = self.width
            if q:
                if item and item[0] == _AT and len(item) == 2:
                    self.error("nothing to repeat", start)
                lo, hi = q
                lazy = possessive = False
                if self.accept("?"):
                    lazy = True
                elif self.accept("+"):
                    possessive = True
                item = self.repeat(item, lo, hi, lazy)
                a *= lo
                b = -1 if b < 0 or hi < 0 and b else b * max(hi, 0)
                if possessive:
                    item = [_LOOK, 2, 0, len(item) + 1] + item + [_MATCH]
                at = self.i
                if self.quantifier():
                    self.error("multiple repeat", at)
            code += item
            least += a
            most = -1 if most < 0 or b < 0 else most + b

    def quantifier(self):
        c = self.peek()
        if c == "*":
            self.i += 1
            return 0, -1
        if c == "+":
            self.i += 1
            return 1, -1
        if c == "?":
            self.i += 1
            return 0, 1
        if c == "{":
            j = self.i
            self.i += 1
            lo = hi = self.number()
            if self.accept(","):
                hi = self.number()
                lo = lo or "0"
                hi = hi or "-1"
            if lo and self.accept("}"):
                lo = int(lo)
                hi = int(hi)
                if max(lo, hi) >= 0x3fffffff:
                    raise OverflowError("the repetition number is too large")
                if 0 <= hi < lo:
                    self.error("min repeat greater than max repeat", j + 1)
                return lo, hi
            self.i = j
        return None

    def number(self):
        s = ""
        while self.peek() and self.peek() in _DIGITS:
            s += self.next()
        return s

    def repeat(self, item, lo, hi, lazy):
        if lo == hi == 1 or not item:
            return item
        if item[0] in (_CHAR, _CHAR_I, _ANY, _ALL, _SET) and self.size(item, 0) == len(item):
            return [_REPEAT, lo, hi, int(lazy)] + item
        if lo == 0 and hi == 1:
            return [_SPLIT, len(item), int(lazy)] + item
        r = self.loops
        self.loops += 1
        body = [_ENTER, r] + item
        n = len(body) + 2
        return [_INIT, r, _LOOP, r, lo, hi, int(lazy), n] + body + [_JUMP, -n - 6]

    def char(self, c, flags):
        if flags & I:
            f = _re.fold(c)
            return [_CHAR_I, f]
        return [_CHAR, c]

    def at(self, what):
        self.width = 0, 0
        return [_AT, what]

    def item(self, flags):
        c = self.next()
        if c == ".":
            return [_ALL if flags & S else _ANY]
        if c == "^":
            return self.at(1 if flags & M else 0)
        if c == "$":
            return self.at(3 if flags & M else 4)
        if c == "[":
            return self.set(flags)
        if c == "(":
            return self.group(flags)
        if c == "\\":
            return self.escape(flags)
        if c in "*+?":
            self.error("nothing to repeat", self.i - 1)
        if c == "{":
            self.i -= 1
            if self.quantifier():
                self.error("nothing to repeat", self.i - 1)
            self.i += 1
        return self.char(ord(c), flags)

    def group(self, flags):
        start = self.i - 1
        if not self.accept("?"):
            return self.capture(flags, None, start)
        c = self.next()
        if c == ":":
            return self.close(self.alternatives(flags), start)
        if c == "P":
            if self.accept("<"):
                name = self.until(">", "group name")
                self.check_name(name)
                return self.capture(flags, name, start)
            if self.accept("="):
                return self.back(self.until(")", "group name"), flags)
            self.error("unknown extension ?P" + self.peek(), start + 1)
        if c == "#":
            while True:
                c = self.next()
                if not c:
                    self.error("missing ), unterminated comment", start)
                if c == ")":
                    return None
        if c == "=" or c == "!" or c == ">":
            body = self.close(self.alternatives(flags), start) + [_MATCH]
            if c != ">":
                self.width = 0, 0
            return [_LOOK, (0, 1, 2)["=!>".index(c)], 0, len(body)] + body
        if c == "<":
            c = self.next()
            if c != "=" and c != "!":
                self.error("unknown extension ?<" + c, start + 1)
            body = self.close(self.alternatives(flags), start)
            lo, hi = self.width
            if lo != hi:
                self.error("look-behind requires fixed-width pattern", start)
            body.append(_MATCH)
            self.width = 0, 0
            return [_LOOK, int(c == "!"), lo, len(body)] + body
        if c == "(":
            name = self.until(")", "group name")
            n = self.find(name)
            yes = self.sequence(flags)
            width = self.width
            self.width = 0, 0
            no = []
            if self.accept("|"):
                no = self.sequence(flags)
                if self.peek() == "|":
                    self.error("conditional backref with more than two branches")
            self.width = self.either(width)
            if no:
                yes += [_JUMP, len(no)]
            return self.close([_IF, n, len(yes)] + yes + no, start)
        on = off = 0
        while c and c in "aiLmsux":
            on |= _FLAGS[c]
            c = self.next()
        if c == "-":
            c = self.next()
            if not c or c not in "imsx":
                self.error("missing flag" if not c or c in ":)" else "unknown flag", self.i - 1)
            while c and c in "imsx":
                off |= _FLAGS[c]
                c = self.next()
        elif not on:
            self.error("unknown extension ?" + c, start + 1)
        if c == ")" and not off:
            self.error("global flags not at the start of the expression", start)
        if c != ":":
            self.error("missing :", self.i - 1)
        if on & U:
            flags &= ~A
        return self.close(self.alternatives((flags | on) & ~off), start)

    def close(self, code, start):
        if not self.accept(")"):
            self.error("missing ), unterminated subpattern", start)
        return code

    def check_name(self, name):
        if not name.isidentifier():
            self.error("bad character in group name %r" % name, self.i - len(name) - 1)

    def capture(self, flags, name, start):
        n = self.ngroups
        self.ngroups += 1
        if name is not None:
            if name in self.names:
                self.error("redefinition of group name %r as group %d; was group %d" % (name, n, self.names[name]))
            self.names[name] = n
        self.open.append(n)
        code = [_START, n] + self.close(self.alternatives(flags), start) + [_END, n]
        self.open.pop()
        return code

    def find(self, name):
        if name[0] in _DIGITS:
            n = int(name)
            if n >= self.ngroups or n == 0:
                self.error("invalid group reference %d" % n, self.i - len(name) - 1)
            return n
        if name not in self.names:
            self.error("unknown group name %r" % name, self.i - len(name) - 1)
        return self.names[name]

    def back(self, name, flags):
        n = self.find(name)
        if n in self.open:
            self.error("cannot refer to an open group")
        self.width = 0, -1
        return [_BACK, n, int(bool(flags & I))]

    def hex(self, n, letter):
        s = "".join(self.p[self.i:self.i + n])
        if len(s) < n or any(c not in "0123456789abcdefABCDEF" for c in s):
            self.error("incomplete escape \\" + letter + s, self.i - 2)
        self.i += n
        return int(s, 16)

    # A code point, or a class as a negative number, or None.
    def common_escape(self, c, flags):
        if c in "dwsDWS":
            n = "dws".index(c.lower()) + 1
            if flags & A or self.isbytes:
                n += 4
            return -(n + 8 if c in "DWS" else n)
        if c in _ESCAPES:
            return _ESCAPES[c]
        if c == "x":
            return self.hex(2, c)
        if not self.isbytes and c == "u":
            return self.hex(4, c)
        if not self.isbytes and c == "U":
            return self.hex(8, c)
        if "a" <= c <= "z" or "A" <= c <= "Z":
            self.error("bad escape \\" + c, self.i - 2)
        return None

    def octal(self, c):
        s = c
        while len(s) < 3 and self.peek() and self.peek() in "01234567":
            s += self.next()
        return int(s, 8)

    def escape(self, flags):
        c = self.next()
        if not c:
            self.error("bad escape (end of pattern)", self.i - 2)
        if c == "A":
            return self.at(0)
        if c == "Z" or c == "z":
            return self.at(2)
        if c == "b" or c == "B":
            return self.at((5 if c == "b" else 6) + (16 if flags & A else 0))
        if c == "0":
            return self.char(self.octal(c), flags)
        if c in _DIGITS:
            if self.peek() and self.peek() in _DIGITS:
                three = "".join(self.p[self.i - 1:self.i + 2])
                if len(three) == 3 and all(d in "01234567" for d in three):
                    self.i += 2
                    if int(three, 8) > 255:
                        self.error("octal escape value \\" + three + " outside of range 0-0o377", self.i - 4)
                    return self.char(int(three, 8), flags)
                c += self.next()
            return self.back(c, flags)
        n = self.common_escape(c, flags)
        if n is None:
            n = ord(c)
        if n < 0:
            return [_SET, 0, 1, n, n]
        return self.char(n, flags)

    def set_item(self, flags):
        c = self.next()
        if not c:
            self.error("unterminated character set", self.set_start)
        if c != "\\":
            return ord(c)
        c = self.next()
        if not c:
            self.error("unterminated character set", self.set_start)
        if c == "b":
            return 8
        if c in "01234567":
            return self.octal(c)
        n = self.common_escape(c, flags)
        return ord(c) if n is None else n

    def set(self, flags):
        self.set_start = self.i - 1
        negate = self.accept("^")
        ranges = []
        first = True
        while first or self.peek() != "]":
            first = False
            at = self.i
            lo = hi = self.set_item(flags)
            if self.peek() == "-" and self.i + 1 < len(self.p) and self.p[self.i + 1] != "]":
                self.i += 1
                hi = self.set_item(flags)
                if lo < 0 or hi < lo:
                    self.error("bad character range " + "".join(self.p[at:self.i]), at)
            ranges += [lo, hi]
        self.i += 1
        return [_SET, int(negate) + (2 if flags & I else 0), len(ranges) // 2] + ranges


class Match:
    def __class_getitem__(cls, item):
        return cls

    def __init__(self, pattern, string, regs, pos, endpos):
        self.re = pattern
        self.string = string
        self._regs = regs
        self.pos = pos
        self.endpos = endpos

    def _index(self, g):
        if isinstance(g, str):
            g = self.re.groupindex.get(g, -1)
        if not 0 <= g <= self.re.groups:
            raise IndexError("no such group")
        return g

    def _get(self, g, default=None):
        r = self._regs
        if r[2 * g + 1] < 0:
            return default
        return _re.cut(self.string, r[2 * g], r[2 * g + 1])

    def group(self, *which):
        if not which:
            return self._get(0)
        if len(which) == 1:
            return self._get(self._index(which[0]))
        return tuple(self._get(self._index(g)) for g in which)

    def __getitem__(self, g):
        return self._get(self._index(g))

    def groups(self, default=None):
        return tuple(self._get(g, default) for g in range(1, self.re.groups + 1))

    def groupdict(self, default=None):
        return {name: self._get(g, default) for name, g in self.re.groupindex.items()}

    def start(self, g=0):
        g = self._index(g)
        return _re.chars(self.string, self._regs[2 * g]) if self._regs[2 * g + 1] >= 0 else -1

    def end(self, g=0):
        return _re.chars(self.string, self._regs[2 * self._index(g) + 1])

    def span(self, g=0):
        return self.start(g), self.end(g)

    @property
    def regs(self):
        return tuple(self.span(g) for g in range(self.re.groups + 1))

    @property
    def lastindex(self):
        n = self._regs[-1]
        return n if n > 0 else None

    @property
    def lastgroup(self):
        for name, g in self.re.groupindex.items():
            if g == self.lastindex:
                return name
        return None

    def expand(self, template):
        return self.re._expand(self.re._template(template), self)

    def __repr__(self):
        return "<re.Match object; span=%r, match=%r>" % (self.span(), self.group())


class Pattern:
    def __class_getitem__(cls, item):
        return cls

    def __init__(self, pattern, flags):
        p = _Parser(pattern, flags)
        self.pattern = pattern
        self._code = p.parse()
        self.flags = p.flags
        self.groups = p.ngroups - 1
        self.groupindex = p.names
        self._isbytes = p.isbytes

    def _check(self, string):
        if self._isbytes == isinstance(string, str):
            if self._isbytes:
                raise TypeError("cannot use a bytes pattern on a string-like object")
            raise TypeError("cannot use a string pattern on a bytes-like object")
        if not self._isbytes and not isinstance(string, str):
            raise TypeError("expected string or bytes-like object, got %r" % type(string).__name__)

    def _run(self, string, pos, endpos, search, whole):
        self._check(string)
        if pos == 0 and endpos is None:
            regs = _re.run(self._code, string, 0, -1, search, whole, False)
            endpos = len(string) if regs else 0
        else:
            n = len(string)
            pos = min(max(pos, 0), n)
            endpos = n if endpos is None else min(max(endpos, 0), n)
            regs = _re.run(self._code, string, _re.offset(string, pos), _re.offset(string, endpos), search, whole, False)
        return Match(self, string, regs, pos, endpos) if regs else None

    def match(self, string, pos=0, endpos=None):
        return self._run(string, pos, endpos, False, False)

    def fullmatch(self, string, pos=0, endpos=None):
        return self._run(string, pos, endpos, False, True)

    def search(self, string, pos=0, endpos=None):
        return self._run(string, pos, endpos, True, False)

    # The registers of one match after another.
    def _all(self, string, pos=0, endpos=None):
        self._check(string)
        start = _re.offset(string, pos)
        end = -1 if endpos is None else _re.offset(string, endpos)
        empty = False
        run = _re.run
        code = self._code
        while True:
            regs = run(code, string, start, end, True, False, empty)
            if not regs:
                return
            yield regs
            start = regs[1]
            empty = regs[0] == start

    def finditer(self, string, pos=0, endpos=None):
        self._check(string)
        n = len(string) if endpos is None else endpos
        return (Match(self, string, regs, pos, n) for regs in self._all(string, pos, endpos))

    def findall(self, string, pos=0, endpos=None):
        cut = _re.cut
        out = []
        none = b"" if self._isbytes else ""
        g = self.groups
        for r in self._all(string, pos, endpos):
            if g == 0:
                out.append(cut(string, r[0], r[1]))
            else:
                t = [cut(string, r[2 * i], r[2 * i + 1]) if r[2 * i + 1] >= 0 else none for i in range(1, g + 1)]
                out.append(t[0] if g == 1 else tuple(t))
        return out

    def split(self, string, maxsplit=0):
        cut = _re.cut
        out = []
        last = 0
        if maxsplit >= 0:
            for r in self._all(string):
                out.append(cut(string, last, r[0]))
                for i in range(1, self.groups + 1):
                    out.append(cut(string, r[2 * i], r[2 * i + 1]) if r[2 * i + 1] >= 0 else None)
                last = r[1]
                maxsplit -= 1
                if maxsplit == 0:
                    break
        out.append(cut(string, last, _re.offset(string, len(string))))
        return out

    # A replacement as a list of strings and group numbers.
    def _template(self, repl):
        isbytes = not isinstance(repl, str)
        if isbytes:
            repl = "".join(chr(c) for c in repl)
        out = []

        def text(s):
            out.append(bytes(ord(c) for c in s) if isbytes else s)

        def group(n, at):
            if n > self.groups:
                raise error("invalid group reference %d" % n, repl, at)
            out.append(n)

        parts = repl.split("\\")
        text(parts[0])
        k = 1
        at = len(parts[0])
        while k < len(parts):
            s = parts[k]
            here = at + 1
            at += 1 + len(s)
            k += 1
            if not s:  # an escaped backslash
                if k == len(parts):
                    raise error("bad escape (end of pattern)", repl, here - 1)
                text("\\" + parts[k])
                at += 1 + len(parts[k])
                k += 1
                continue
            c = s[0]
            n = 1
            if c == "g":
                j = s.find(">")
                if s[1:2] != "<" or j < 0:
                    raise error("missing <" if s[1:2] != "<" else "missing >, unterminated name", repl, here)
                name = s[2:j]
                if name.isdigit():
                    group(int(name), here + 2)
                elif name in self.groupindex:
                    out.append(self.groupindex[name])
                elif not name.isidentifier():
                    raise error("bad character in group name %r" % name if name else "missing group name", repl, here + 2)
                else:
                    raise IndexError("unknown group name %r" % name)
                n = j + 1
            elif c in _DIGITS:
                while n < 3 and s[n:n + 1] and s[n] in "01234567":
                    n += 1
                if c == "0" or n == 3 and c in "0123":
                    text(chr(int(s[:n], 8)))
                else:
                    n = 2 if s[1:2] and s[1] in _DIGITS else 1
                    group(int(s[:n]), here)
            elif c in _ESCAPES or c == "b":
                text(chr(_ESCAPES.get(c, 8)))
            elif "a" <= c <= "z" or "A" <= c <= "Z":
                raise error("bad escape \\" + c, repl, here - 1)
            else:
                text("\\" + c)
            text(s[n:])
        return [x for x in out if x or x == 0 and isinstance(x, int)]

    def _expand(self, template, m):
        none = b"" if self._isbytes else ""
        return none.join([m._get(x, none) if isinstance(x, int) else x for x in template])

    def subn(self, repl, string, count=0):
        cut = _re.cut
        out = []
        last = n = 0
        fixed = None
        template = None
        if not callable(repl):
            template = self._template(repl)
            if not any(isinstance(x, int) for x in template):
                fixed = (b"" if self._isbytes else "").join(template)
        end = len(string)
        for r in self._all(string):
            out.append(cut(string, last, r[0]))
            if fixed is not None:
                out.append(fixed)
            elif template is not None:
                out.append(self._expand(template, Match(self, string, r, 0, end)))
            else:
                out.append(repl(Match(self, string, r, 0, end)))
            last = r[1]
            n += 1
            if n == count:
                break
        if not n:
            return string, 0
        out.append(cut(string, last, _re.offset(string, end)))
        return (b"" if self._isbytes else "").join(out), n

    def sub(self, repl, string, count=0):
        return self.subn(repl, string, count)[0]

    def __eq__(self, other):
        return isinstance(other, Pattern) and self.pattern == other.pattern and self.flags == other.flags

    def __hash__(self):
        return hash(self.pattern) ^ self.flags

    def __repr__(self):
        names = [n for f, n in ((I, "IGNORECASE"), (M, "MULTILINE"), (S, "DOTALL"), (X, "VERBOSE"), (A, "ASCII")) if self.flags & f]
        return "re.compile(%r%s)" % (self.pattern, ", " + "|".join("re." + n for n in names) if names else "")


_cache = {}


def compile(pattern, flags=0):
    if isinstance(pattern, Pattern):
        if flags:
            raise ValueError("cannot process flags argument with a compiled pattern")
        return pattern
    if not isinstance(pattern, (str, bytes, bytearray)):
        raise TypeError("first argument must be string or compiled pattern")
    key = (type(pattern), pattern, flags)
    p = _cache.get(key)
    if p is None:
        if len(_cache) >= 64:
            _cache.clear()
        p = _cache[key] = Pattern(pattern, flags)
    return p


def purge():
    _cache.clear()


def match(pattern, string, flags=0):
    return compile(pattern, flags).match(string)


def fullmatch(pattern, string, flags=0):
    return compile(pattern, flags).fullmatch(string)


def search(pattern, string, flags=0):
    return compile(pattern, flags).search(string)


def findall(pattern, string, flags=0):
    return compile(pattern, flags).findall(string)


def finditer(pattern, string, flags=0):
    return compile(pattern, flags).finditer(string)


def split(pattern, string, maxsplit=0, flags=0):
    return compile(pattern, flags).split(string, maxsplit)


def sub(pattern, repl, string, count=0, flags=0):
    return compile(pattern, flags).sub(repl, string, count)


def subn(pattern, repl, string, count=0, flags=0):
    return compile(pattern, flags).subn(repl, string, count)


def escape(pattern):
    special = "()[]{}?*+-|^$\\.&~# \t\n\r\v\f"
    if isinstance(pattern, str):
        return "".join(["\\" + c if c in special else c for c in pattern])
    return b"".join([b"\\" + bytes([c]) if chr(c) in special else bytes([c]) for c in pattern])


class Scanner:
    """Cuts a text into pieces: Scanner([(pattern, function or value), ...]).scan(text)"""

    def __init__(self, lexicon, flags=0):
        self.lexicon = [(compile(p, flags), action) for p, action in lexicon]

    def scan(self, string):
        out, at = [], 0
        while at < len(string):
            for pattern, action in self.lexicon:
                self.match = m = pattern.match(string, at)
                if m and m.end() > at:
                    if callable(action):
                        action = action(self, m.group())
                    if action is not None:
                        out.append(action)
                    at = m.end()
                    break
            else:
                break
        return out, string[at:]
