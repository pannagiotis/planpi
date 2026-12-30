#!/usr/bin/env python3
"""Takes modules for root/lib from the standard library of this computer's CPython (made with 3.13),
without comments and descriptions, and makes root/lib/unicodedata.bin. What was changed for Plan Π is
below. The results are kept in the source tree, so this only has to run again to change them."""
import array, ast, io, os, struct, sys, sysconfig, tokenize, unicodedata

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = sysconfig.get_paths()["stdlib"]
TO = HERE + "/root/lib"

MODULES = {
    "numbers": [],
    "_pydecimal:decimal": [
        ("_PyHASH_MODULUS = sys.hash_info.modulus\n", ""), ("_PyHASH_INF = sys.hash_info.inf\n", ""), ("_PyHASH_NAN = sys.hash_info.nan\n", ""),
        ("_PyHASH_10INV = pow(10, _PyHASH_MODULUS - 2, _PyHASH_MODULUS)\n", ""), ("-_PyHASH_INF", "-314159"), ("_PyHASH_INF", "314159"),
        ("""        if self._exp >= 0:
            exp_hash = pow(10, self._exp, _PyHASH_MODULUS)
        else:
            exp_hash = pow(_PyHASH_10INV, -self._exp, _PyHASH_MODULUS)
        hash_ = int(self._int) * exp_hash % _PyHASH_MODULUS
        ans = hash_ if self >= 0 else -hash_
        return -2 if ans == -1 else ans""", """        return hash(int(self)) if self == int(self) else hash(float(self))""")],
    "configparser": [], "shlex": [], "ipaddress": [], "copyreg": [], "optparse": [], "gettext": [("os.path.join(sys.base_prefix, 'share', 'locale')", "'/lib/locale'")],
    "queue": [], "graphlib": [], "difflib": [], "reprlib": [], "uuid": [("Enum, _simple_enum", "Enum"), ("@_simple_enum(Enum)\nclass SafeUUID:", "class SafeUUID(Enum):")],
    "sched": [("Event.%s.__doc__" % n, "_") for n in "time priority sequence action argument kwargs".split()],
    "calendar": [("IntEnum, global_enum", "IntEnum"), ("@global_enum\nclass Month", "class Month"), ("@global_enum\nclass Day", "class Day"),
                 ("\nmdays = ", "\nglobals().update(Month.__members__)\nglobals().update(Day.__members__)\n\nmdays = ")], 
    "linecache": [], "mimetypes": [],
    "textwrap": [], "_markupbase": [], "html/parser": [], "html/entities": [],
    "xml/etree/__init__": [], "xml/etree/ElementTree": [], "xml/etree/ElementPath": [],
    "tomllib/__init__": [], "tomllib/_parser": [], "tomllib/_re": [], "tomllib/_types": [],
}


def strip(text):
    """Without descriptions and comments: they would only take time and memory."""
    lines = text.split("\n")
    drop, instead = set(), {}
    for node in ast.walk(ast.parse(text)):
        body = getattr(node, "body", None)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
            d = body[0]
            drop.update(range(d.lineno, d.end_lineno + 1))
            if len(body) == 1:
                instead[d.lineno] = " " * d.col_offset + "pass"
    for t in tokenize.generate_tokens(io.StringIO(text).readline):
        if t.type == tokenize.COMMENT:
            before = lines[t.start[0] - 1][:t.start[1]].rstrip()
            if t.start[0] not in drop:
                instead[t.start[0]] = before
    out = []
    for number, line in enumerate(lines, 1):
        line = instead.get(number, None if number in drop else line)
        if line is not None and (line.strip() or (out and out[-1].strip())):
            out.append(line.rstrip())
    return "\n".join(out).strip("\n") + "\n"


def modules():
    for name, changes in MODULES.items():
        source, _, name = name.partition(":")
        text = strip(open(f"{LIB}/{source}.py").read())
        for old, new in changes:
            assert text.count(old) == 1, (source, old, text.count(old))
            text = text.replace(old, new)
        path = f"{TO}/{name or source}.py"
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(f'"""From CPython {sys.version_info.major}.{sys.version_info.minor}; see LICENSE.txt and tools/make_library.py."""\n' + text)


def characters():
    """Runs of characters with the same properties; what characters are made of; numbers."""
    kinds, starts, which = [], array.array("I"), array.array("H")
    for c in range(0x110000):
        ch = chr(c)
        p = unicodedata.category(ch), unicodedata.bidirectional(ch), unicodedata.east_asian_width(ch), unicodedata.combining(ch), unicodedata.mirrored(ch)
        if p not in kinds:
            kinds.append(p)
        k = kinds.index(p)
        if not which or which[-1] != k:
            starts.append(c)
            which.append(k)
    codes, at, pool, tags = array.array("I"), array.array("H"), array.array("I"), [""]
    numbers, first, second, digits = array.array("I"), array.array("i"), array.array("H"), array.array("B")
    single = array.array("I")                       # made of others, but not put together again
    for c in range(0x110000):
        ch = chr(c)
        d = unicodedata.decomposition(ch)
        if d:
            words = d.split()
            tag = words.pop(0) if d[0] == "<" else ""
            if tag not in tags:
                tags.append(tag)
            codes.append(c)
            at.append(len(pool))
            pool.append(tags.index(tag) << 24 | len(words))
            pool.extend(int(w, 16) for w in words)
            if not tag and unicodedata.normalize("NFC", ch) != ch:
                single.append(c)
        n = unicodedata.numeric(ch, None)
        if n is not None and not 0x3400 <= c < 0xA000 and not 0xF900 <= c < 0xFB00 and c < 0x20000:
            from fractions import Fraction
            f = Fraction(n).limit_denominator(1000)
            if abs(f.numerator) < 1 << 31:
                numbers.append(c)
                first.append(f.numerator)
                second.append(f.denominator)
                digits.append((unicodedata.decimal(ch, None) is not None) * 2 + (unicodedata.digit(ch, None) is not None))
    text = repr((unicodedata.unidata_version, kinds, tags)).encode()
    parts = [text, starts.tobytes(), which.tobytes(), codes.tobytes(), at.tobytes(), pool.tobytes(), single.tobytes(), numbers.tobytes(), first.tobytes(), second.tobytes(), digits.tobytes()]
    assert len(pool) < 65536 and sys.byteorder == "little"
    with open(TO + "/unicodedata.bin", "wb") as f:
        f.write(struct.pack(f"<{len(parts)}I", *map(len, parts)) + b"".join(parts))


if __name__ == "__main__":
    modules()
    characters()
