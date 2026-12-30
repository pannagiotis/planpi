"""Tests the documents of /apps/writer.py on this computer: random editing, damaged files, and,
if it is installed, whether LibreOffice reads the same out of a .docx file. writer.py [rounds] [seed]"""
import ctypes, io, os, random, re, subprocess, sys, tempfile, types, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "../../root")
OUT = os.path.join(HERE, "../../build/host/writer")
os.makedirs(OUT, exist_ok=True)
subprocess.run(["gcc", "-shared", "-fPIC", "-O2", "-fwrapv", "-o", OUT + "/font.so", os.path.join(HERE, "../../src/python/font.c")], check=True)
C = ctypes.CDLL(OUT + "/font.so")


class RawFont(ctypes.Structure):
    _fields_ = [("data", ctypes.c_void_p), ("size", ctypes.c_size_t)] + [(n, ctypes.c_int) for n in ("units", "ascent", "descent", "gap", "count")]


class Font:
    """What src/python/modfont.c does."""
    def __init__(self, data):
        self.data, self.raw, self.known = ctypes.create_string_buffer(data, len(data)), RawFont(), {}
        if not C.font_open(ctypes.byref(self.raw), self.data, ctypes.c_size_t(len(data))):
            raise ValueError
    def pixels(self, units, size): return (units * size * 2 // (self.raw.units * 10) + 1) >> 1
    def widths(self, text, size):
        out, units = [], 0
        for c in text:
            out.append(self.pixels(units, size))
            if c not in self.known:
                self.known[c] = C.font_advance(ctypes.byref(self.raw), C.font_find(ctypes.byref(self.raw), ord(c)))
            units += self.known[c]
        return out + [self.pixels(units, size)]
    def height(self, size): return tuple(self.pixels(n, size) for n in (self.raw.ascent, self.raw.descent, self.raw.gap))


def module(name, **what):
    sys.modules[name] = types.ModuleType(name)
    sys.modules[name].__dict__.update(what)


class DeflateIO:
    def __init__(self, stream, kind, bits): self.stream = stream
    def __enter__(self): return self
    def __exit__(self, *_): pass
    def write(self, data):
        z = zlib.compressobj(6, zlib.DEFLATED, -15)
        self.stream.write(z.compress(data) + z.flush())
    def read(self, n):
        try:
            return zlib.decompressobj(-15).decompress(self.stream.read(), n)
        except zlib.error:
            raise OSError


def picture(width, height, color=(40, 120, 200)):
    """A PNG file."""
    part = lambda kind, data: len(data).to_bytes(4, "big") + kind + data + zlib.crc32(kind + data).to_bytes(4, "big")
    rows = b"".join(b"\0" + bytes(color) * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", width.to_bytes(4, "big") + height.to_bytes(4, "big") + b"\x08\x02\0\0\0")
            + part(b"IDAT", zlib.compress(rows)) + part(b"IEND", b""))


def image_size(data):
    data = bytes(data)
    return (int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big"), "png") if data[:4] == b"\x89PNG" and len(data) > 24 else None


def image_ppm(data, width, height, background):
    if not image_size(data):
        raise ValueError
    return b"P6 %d %d 255\n" % (width, height)


files, answers = {}, []
module("_image", size=image_size, ppm=image_ppm)
module("gallery", choose=lambda title: random.choice(PICTURES))
PICTURES = []
for n, size in enumerate(((30, 20), (400, 300), (2000, 500), (300, 2500))):
    PICTURES.append(f"{OUT}/{n}.png")
    open(PICTURES[-1], "wb").write(picture(*size))
module("_font", Font=Font)
module("deflate", RAW=1, DeflateIO=DeflateIO)
def replace(path, old, new): files[path] = new; return True
module("planpi", UP=0x200000, DOWN=0x200001, LEFT=0x200002, RIGHT=0x200003, HOME=0x200004, END=0x200005, PAGE_UP=0x200006, PAGE_DOWN=0x200007, DELETE=0x200008,
       F1=0x20000A, SHIFT=0x400000, CTRL=0x800000, SPECIAL=0x200000, changes=lambda p: 1, replace=replace)


class Part:
    def __init__(self): self.parts, self.folder, self.text, self.properties = {}, OUT, "", {}
    def add(self, kind, name, *a, **k): self.parts[name] = Part(); return self.parts[name]
    def __getitem__(self, name): return self.parts[name]
    def set(self, **k): self.properties.update(k)
    def size(self): return 880, 660
module("window", Window=lambda *a, **k: Part(), dialog=lambda *a: answers.pop(0) if answers else None, change=lambda folder, text, **k: drawn.append((text, k)))
drawn = []
sys.dont_write_bytecode = True          # root becomes part of the kernel
sys.path.append(ROOT + "/lib")          # last: some of its modules are named as those of this computer's Python
import importlib.util
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = sys.modules[name] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m
fonts = load("fonts", ROOT + "/lib/fonts/__init__.py")
fonts.FOLDER = ROOT + "/lib/fonts"
document, docx = load("document", ROOT + "/lib/document.py"), load("docx", ROOT + "/lib/docx.py")
writer = load("writer", ROOT + "/apps/writer.py")
import builtins, itertools, time
clock = itertools.count(0, 300)
time.ticks_ms, time.ticks_diff = lambda: next(clock), lambda a, b: a - b
writer.open = lambda path, mode="r": io.StringIO(files.get(path, "")) if path == "/clipboard" else builtins.open(path, mode)
K = sys.modules["planpi"]
PROPERTIES = "text", "runs", "style", "align", "kind", "level", "spacing", "new_page"
crc = lambda data: zlib.crc32(data)
def plain(runs): return [(n, look[:7] + tuple((crc(q.data), q.width, q.height, q.about) for q in look[7:])) for m, look in runs for n in ([m] if len(look) == 7 else [1] * m)]    # equal pictures are one run, or several
def same(a, b): return [[plain(getattr(p, n)) if n == "runs" else getattr(p, n) for n in PROPERTIES] for p in a.paragraphs] == [
    [plain(getattr(p, n)) if n == "runs" else getattr(p, n) for n in PROPERTIES] for p in b.paragraphs]


def verify(w):
    """What must always be true."""
    d = w.document
    fresh = document.Document([p.but() for p in d.paragraphs], d.page)
    assert fresh.starts == d.starts and fresh.end == d.end, "places on the pages"
    for p in d.paragraphs:
        assert sum(n for n, _ in p.runs) == len(p.text), "runs"
        at = 0
        for n, look in p.runs:
            assert (len(look) == 8) == (document.HOLDER in p.text[at:at + n]) and (len(look) == 7 or p.text[at:at + n] == document.HOLDER * n), "pictures"
            at += n
        lines = p.lines
        assert lines[0].start == 0 and lines[-1].end == len(p.text) and all(a.end == b.start for a, b in zip(lines, lines[1:])), "lines"
        for line in lines:
            shown = p.text[line.start:line.end].rstrip(" \n")
            wide = p.x_of(line, line.start + len(shown))
            assert wide <= d.width() + 1 or not set(shown[:-1]) & set(" -\t\ufffc"), ("too wide", shown, wide)
    p, i = w.cursor
    assert 0 <= p < len(d.paragraphs) and 0 <= i <= len(d.paragraphs[p].text), "cursor"
    x, y, line = d.place(p, i)
    q = d.at(x, y + 1)
    if d.paragraphs[p].x_of(line, i) >= line.x and d.paragraphs[p].text[max(0, i - 1):i] not in (" ", "\n"):
        assert q[0] == p and (abs(q[1] - i) <= 3 or document.HOLDER in d.paragraphs[p].text), ("clicking there", (p, i), q)


def edit(rounds, seed):
    r = random.Random(seed)
    w = writer.Writer(None)
    words = "a", "word", "longer", "Ελληνικά", "extraordinary", "-", "x" * 90, "end.", "αβγ-δεζ", "1.", "\t", "\u4e2d"
    keys = [K.UP, K.DOWN, K.LEFT, K.RIGHT, K.HOME, K.END, K.PAGE_UP, K.PAGE_DOWN]
    for n in range(rounds):
        what = r.randrange(16)
        if n % 40 == 39:
            w.key(1 << 23 | K.END)
            w.anchor = None
            w.type_text("\n".join(" ".join(r.choice(words) for _ in range(r.randrange(60))) for _ in range(12)))
        elif what < 5:
            for c in " ".join(r.choice(words) for _ in range(r.randrange(1, 9))):
                w.key(ord(c))
        elif what < 7:
            w.key(r.choice((10, 10, 8, K.DELETE, 9, 9 | K.SHIFT, 8, K.DELETE | K.CTRL)))
        elif what < 11:
            for _ in range(r.randrange(1, 12)):
                w.key(r.choice(keys) | r.choice((0, 0, K.SHIFT, K.CTRL, K.SHIFT | K.CTRL)))
        elif what == 11:
            name, table = r.choice((("style", writer.STYLES), ("font", writer.FONTS), ("size", writer.SIZES), ("color", writer.COLORS), ("align", writer.ALIGNS), ("list", writer.LISTS), ("spacing", writer.SPACINGS)))
            w.choose(name, r.randrange(len(table)))
        elif what == 12:
            w.actions[r.choice(("B", "I", "U", "S", "Page break", "Cut", "Copy", "Paste", "Paste"))](w)
        elif what == 13:
            w.key(r.choice((26, 26, 25)))
        elif what == 14:
            w.press(r.randrange(880), r.randrange(560)); w.drag(r.randrange(880), r.randrange(560)); w.release()
        elif r.randrange(3) == 0:
            random.seed(n)
            w.insert_picture()
            w.draw()
            p, i = w.cursor
            w.anchor = p, i - 1
            assert w.chosen_picture()
            if r.randrange(2):
                w.actions[r.choice(writer.PICTURE_MENU[3:])](w)
            else:                                   # by a corner
                x, y, wide, high = d.picture_box(p, i - 1) if (d := w.document) else 0
                w.press(x + wide + w.left(), y + high - w.top)
                assert w.resizing
                w.drag(r.randrange(880), r.randrange(560)); w.draw(); w.release()
        elif r.randrange(4) == 0:
            answers[:] = [r.choice(("a", "or", "end.", "γ")), r.choice(("", "a", "other", "two words"))]
            w.replace()
        w.draw()
        verify(w)
        if r.randrange(3):                          # else, nearly everything would soon be deleted
            w.anchor = None
        if n % 25 == 0:
            again, lost = docx.read(docx.write(w.document))
            for a, b in zip(again.paragraphs, w.document.paragraphs):
                assert same(document.Document([a]), document.Document([b])), ("through a file", [(getattr(a, n), getattr(b, n)) for n in PROPERTIES if n != "runs"], str(plain(a.runs))[:600], str(plain(b.runs))[:600])
            assert again.page == w.document.page, again.page
            assert not lost and same(again, w.document), ("through a file", lost)
    now = [p.but() for p in w.document.paragraphs]
    count = 0
    while w.undos:
        w.again(True); count += 1
    verify(w)
    for _ in range(count):
        w.again(False)
    assert same(document.Document(now), w.document), "undo and redo"
    return w


def damaged(data, rounds):
    r = random.Random(3)
    parts = docx.unzip(data, lambda n: True)
    good = 0
    for n in range(rounds):
        if n % 2:                                   # the archive itself
            bad = bytearray(data)
            for _ in range(r.randrange(1, 6)):
                bad[r.randrange(len(bad))] = r.randrange(256)
            bad = bytes(bad[:r.randrange(len(bad))] if n % 8 == 1 else bad)
        else:                                       # the XML in it
            new = dict(parts)
            name = r.choice(["word/document.xml", "word/document.xml", "word/styles.xml", "word/numbering.xml", "word/_rels/document.xml.rels"])
            x = bytearray(new[name])
            for _ in range(r.randrange(1, 10)):
                a = r.randrange(len(x)); b = min(a + r.randrange(200), len(x))
                x[a:b] = r.choice((b"", x[a:b] * 2, b"<w:p>", b"<w:r><w:t>", b"</w:pPr>", b"<w:tbl>", b'"', b">", b"<w:drawing>", b"</w:drawing>", b"<w:pict>", b'r:embed="rId3"', b'cx="0"', b"-99999999999"))
            new[name] = bytes(x)
            bad = docx.make_zip(list(new.items()))
        try:
            d, _ = docx.read(bad)
            d.draw(0, 600, 10)
            good += 1
        except docx.Unreadable:
            pass
    print(f"ok    {rounds} damaged files, {good} still readable")


def close(a, b):
    """The same looks; LibreOffice rounds the sizes of pictures, and they have no font there."""
    a, b = ([(n, look) for m, look in x for n in ([m] if len(look) == 7 else [1] * m)] for x in (a, b))
    if [(n, look[:7] if len(look) == 7 else 8) for n, look in a] != [(n, look[:7] if len(look) == 7 else 8) for n, look in b]:
        return False
    return all(abs(p.width - q.width) <= 1 and abs(p.height - q.height) <= 1 and p.data == q.data for (_, x), (_, y) in zip(a, b) for p, q in zip(x[7:], y[7:]))


def office(w):
    """LibreOffice must see the same words, and give back a file that Writer understands."""
    with tempfile.TemporaryDirectory() as t:
        open(t + "/a.docx", "wb").write(docx.write(w.document))
        def convert(kind, to):
            subprocess.run(["soffice", "-env:UserInstallation=file://" + t + "/profile", "--headless", "--convert-to", kind, "--outdir", to, t + "/a.docx"], check=True, capture_output=True, timeout=180)
        convert("txt:Text (encoded):UTF8", t)
        text = open(t + "/a.txt", encoding="utf-8-sig").read()
        want = [p.text for p in w.document.paragraphs]
        flat = lambda s: re.sub(r"[\s\ufffc]+", "", s)
        lines = [re.sub(r"^\s*(\u2022|\u25cb|\u25e6|\u25aa|\d+\.|[a-z]\.) ", "", l) if p.kind else l for l, p in zip(text.split("\n"), w.document.paragraphs)]
        a, b = flat("".join(want)), flat("".join(lines))
        n = next((n for n, (c, d) in enumerate(zip(a, b)) if c != d), min(len(a), len(b)))
        assert a == b, ("LibreOffice reads other words", a[max(0, n - 40):n + 40], b[max(0, n - 40):n + 40])
        convert("docx", t + "/out")
        back, lost = docx.read(open(t + "/out/a.docx", "rb").read())
        for a, b in zip(w.document.paragraphs, back.paragraphs):
            assert a.text == b.text and close(a.runs, b.runs) and (a.align, a.style, a.kind) == (b.align, b.style, b.kind), [(x, y) for x, y in zip(plain(a.runs), plain(b.runs)) if x != y][:4] + [a.text == b.text, a.align, b.align, a.style, b.style, a.kind, b.kind]
            assert not a.kind or a.level == b.level
            assert a.spacing == b.spacing, (a.spacing, b.spacing)
        assert len(back.paragraphs) == len(w.document.paragraphs)
        convert("pdf", os.path.abspath(OUT))
        pages = len(re.findall(rb"/Type\s*/Page\b", open(OUT + "/a.pdf", "rb").read()))
        print(f"ok    LibreOffice reads the same; {pages} pages there, {w.document.pages()} here")


if __name__ == "__main__":
    rounds, seed = int(sys.argv[1]) if len(sys.argv) > 1 else 300, int(sys.argv[2]) if len(sys.argv) > 2 else 1
    for n in range(8):
        w = edit(rounds, seed + n)
    print(f"ok    8 times {rounds} random changes, drawn and undone; the last has {len(w.document.paragraphs)} paragraphs on {w.document.pages()} pages")
    damaged(docx.write(w.document), rounds * 4)
    import shutil
    if shutil.which("soffice"):
        office(w)
