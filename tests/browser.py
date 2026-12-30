"""The browser, used with the mouse and keyboard on a site made here, some of it hostile."""
import http.server, io, os, random, re, shutil, sys, time

from desktop import Mouse
from network import serve
from smoke import VM, check

RED = (b"\x89PNG\r\n\x1a\n" b"\x00\x00\x00\rIHDR\x00\x00\x00\x02\x00\x00\x00\x02\x08\x02\x00\x00\x00")


def png(w, h, color):
    import struct, zlib
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\0" + bytes(color) * w) * h)) + chunk(b"IEND", b""))


NASTY = {
    "deep": b"<div>" * 20000 + b"at the bottom" + b"</div>" * 20000,
    "lists": b"<ul><li>" * 3000 + b"innermost",
    "tables": b"<table><tr><td>" * 100 + b"inside" + b"</table>" * 100,
    "tabless": b"<p>shown" + b"<table><tr><td>" * 500 + b"too far to the right" + b"</table>" * 500,
    "wide": b"<table><tr>" + b"<td>cell" * 3000 + b"</table>",
    "spans": b"<table><tr><td colspan=99999999 rowspan=99999999>big<tr><td>next</table>",
    "word": b"<p>" + b"x" * 200000 + b"<p>after",
    "cut": b"<p>shown<a href=\"never ends",
    "comment": b"<p>shown<!-- never ends <p>hidden",
    "script": b"<p>shown<script>document.write('hidden')",
    "quotes": b"<p title='\"><b x=\"'>shown</b><i '\"'\"'>end</i>",
    "entities": b"<p>&#0;&#xFFFFFFFFFF;&#55555;&nosuch;&amp;&#x41 &#99999999999999999999;shown",
    "bytes": bytes(random.Random(1).randrange(256) for _ in range(60000)) + b"<p>shown",
    "tags": b"".join(b"<%s %s>" % (random.Random(i).choice([b"table", b"tr", b"td", b"/table", b"/tr", b"/td", b"p", b"/p", b"li", b"ul", b"/ul", b"a href=x", b"/a", b"form", b"/form",
                      b"input", b"select", b"option", b"/select", b"h1", b"/h1", b"img src=/red.png width=9999999 height=1", b"pre", b"/pre", b"textarea", b"/textarea", b"hr", b"br", b"center", b"dl", b"dt"]),
                     random.Random(-i).choice([b"", b"id=a", b"align=center", b"colspan=9", b"rowspan=7", b"hidden"])) + b"w%d " % i for i in range(4000)) + b"shown",
    "image": b"<p>before<img src=/broken.png><img src=/huge.png><img src='data:image/png;base64,AAAA'><img src=/red.png width=100000 height=100000><img src=\"\"><p>after",
    "file": "<p>kind: button\nfile: /secret\n\n<p>".encode(),
}
NASTY_STYLES = {
    "rules": b"".join(b"div div div .a%d div{color:red}" % i for i in range(8000)),
    "flex": b"div,p,span{display:flex;padding:99999px;margin:-5px;width:200%}",
    "grid": b"body{display:grid;grid-template-columns:repeat(999999999,1fr)} *{grid-column:span 99999;grid-row:span 99999}",
    "variables": b":root{--a:x;" + b"".join(b"--%c:" % (98 + i) + b"var(--%c) " % (97 + i) * 200 + b";" for i in range(20)) + b"} p{color:var(--u)}",
    "import": b"@import '/style/import';p{color:red}",
    "invisible": b"*{display:none!important}",
    "file": b"p{background:url(file:///secret);color:red\n\nkind: button}",
    "bytes": bytes(random.Random(2).randrange(256) for _ in range(30000)),
}
seen, late = [], []


class Site(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def answer(self, body, status=200, kind="text/html; charset=utf-8", headers=()):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path, _, query = self.path.partition("?")
        seen.append((path, dict(self.headers)))
        if path == "/":
            self.answer("""<title>Test &amp; site</title><h1>Καλημέρα</h1><p>One <b>bold</b> word and <a href="second?x=1&amp;y=2">the second page</a>.
                <script>document.write("SCRIPT RAN")</script><style>p { color: red }</style><noscript>no scripts here</noscript>
                <p><img src="/red.png" width="64" height="48" alt="a red one"><p style="display: none">INVISIBLE</p>
                <table><tr><th>Name<th>Number<tr><td>first<td align=right>1<tr><td>second<td align=right>22</table>
                <form action="/form"><input name="q" value="old"><input type=hidden name=h value="hid"><input type=checkbox name=c checked>
                <select name=s><option value=1>One<option value=2 selected>Two</select><input type=submit value="Go on"></form>
                <ol><li>alpha<li>beta</ol><pre>  as   it
    is</pre>""".encode(), headers=[("Set-Cookie", "session=abc; Path=/"), ("Set-Cookie", "other=1; Domain=com")])
        elif path == "/styled":
            self.answer(b"""<title>Styled</title><link rel=stylesheet href=/a.css><link rel=stylesheet href=/print.css media=print>
                <div class=row><div class=side>Side</div><div class=main><p>Main <a href=/second>link</a></div></div><p class=hide>UNSEEN
                <form action=/form><input name=q value=1><input type=submit value=Go></form>""")
        elif path == "/a.css":
            self.answer(b"@import url(b.css);.row{display:flex;gap:16px}.main{flex:1;background:#00ff00}body{background:#204060;color:#fff}.x{background:url(/spy.png)}p{background:url(/spy.png)}", kind="text/css")
        elif path == "/b.css":
            self.answer(b".side{width:160px;background:#ff0000}.hide{visibility:hidden}[type=submit]{background:#0000ff}", kind="text/css")
        elif path.startswith("/ugly/"):
            self.answer(b"<link rel=stylesheet href=/style/" + path[6:].encode() + b"><div><div><div><p>shown <span>words</span><p>after</div></div></div>")
        elif path.startswith("/style/"):
            self.answer(NASTY_STYLES[path[7:]], kind="text/css")
        elif path == "/lagging":                        # shown before its styles are there; they come between the pictures
            self.answer(b"""<title>Lagging</title><link rel=stylesheet href=/lag/4.css><link rel=stylesheet href=/lag/6.css><p>early<p><img src=/red.png width=64 height=48>"""
                        + b"".join(b"<p><img src=/late/lag%d.png>" % i for i in range(30)) + b"<p>EOF")
        elif path.startswith("/lag/"):
            time.sleep(int(path[5]))
            self.answer((b"" if path[5] == "1" else b"@import url(/lag/1.css);") + b"p{color:#00%s00}" % (b"ff" if path[5] == "6" else b"80"), kind="text/css")
        elif path == "/plumb":
            self.answer(b"<title>Plumb</title><p>/welcome.txt<p>2026-11-03<p><a href=/second>a link</a>")
        elif path == "/clear.png":
            import struct, zlib
            chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
            self.answer(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 28, 28, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress((b"\0" + bytes(4 * 28)) * 28)) + chunk(b"IEND", b""), kind="image/png")
        elif path == "/seethrough":
            self.answer(b"<body style='background: #fff'><p>box<div style='position: absolute; left: 20px; top: 60px; width: 24px; height: 24px; border: 2px solid #123456'></div><img src=/clear.png style='position: absolute; left: 20px; top: 60px'><img src=/red.png width=20 height=20>")
        elif path == "/red.png":
            self.answer(png(64, 48, (250, 10, 10)), kind="image/png")
        elif path.startswith("/late/"):                 # a server that needs long for each picture
            late.append(time.time())
            time.sleep(2)
            self.answer(png(64, 48, (10, 10, 250)), kind="image/png")
        elif path == "/home/pictures":
            self.answer(b"""<title>Pictures</title><p>four<p><img src=/late/1.png width=64 height=48><img src=/late/2.png width=64 height=48>
                <img src=/late/3.png><img src=/late/4.png><p>one of many sizes<p><img width=64 height=48 src=/wide/1000.png
                srcset="/wide/1000.png 1000w, /wide/500.png 500w,/wide/100.png 100w,/wide/50.png 50w, /wide/x.png 2x"><p>EOF""")
        elif path.startswith("/wide/"):
            self.answer(png(64, 48, (10, 250, 10)), kind="image/png")
        elif path == "/new":
            self.answer(b"""<title>New</title><style>.b{width:40px;height:40px;background:url("data:image/svg+xml,<svg viewBox='0 0 4 4'><rect width='4' height='4' fill='%2300ff00'/></svg>")}</style>
                <p><img src=/blue.webp width=60 height=40> <svg width=30 height=30 viewBox="0 0 3 3"><path d="M0 0h3v3H0z" fill="red"/></svg><div class=b></div>
                <details><summary>More</summary><p>INSIDE</details><form action=/form><label><input type=checkbox name=box value=yes>a label</label> <input type=hidden name=t value="two lines"><button>Send</button></form>""")
        elif path == "/blue.webp":
            from PIL import Image
            data = io.BytesIO()
            Image.new("RGB", (30, 20), (20, 120, 200)).save(data, "webp")
            self.answer(data.getvalue(), kind="image/webp")
        elif path == "/broken.png":
            self.answer(png(64, 48, (250, 10, 10))[:70] + b"garbage" * 20, kind="image/png")
        elif path == "/huge.png":
            import struct
            self.answer(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", 60000, 60000) + b"\x08\x02\0\0\0" + b"x" * 60, kind="image/png")
        elif path == "/long":
            self.answer(b"<p>top<p>" + b"<br>".join(b"row %d" % i for i in range(300)) + b"<p id=end>the end<p><a href=/>first page</a>")
        elif path == "/download":
            self.answer(b"\0\1\2 data", kind="application/zip", headers=[("Content-Disposition", 'attachment; filename="../../apps/files.py"')])
        elif path == "/slow":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            try:
                for _ in range(200):
                    self.wfile.write(b"<p>slowly")
                    self.wfile.flush()
                    time.sleep(0.1)
            except OSError:
                pass
            self.close_connection = True
        elif path == "/bomb":
            import gzip
            self.answer(gzip.compress(b"<p>" + b"0 " * 100_000_000), headers=[("Content-Encoding", "gzip")])
        elif path == "/circle":
            self.answer(b"", 302, headers=[("Location", "/circle")])
        elif path == "/away":
            self.answer(b"", 302, headers=[("Location", "file:///settings")])
        elif path[1:] in NASTY:
            self.answer(NASTY[path[1:]])
        else:
            self.answer(f"<title>Second</title><p>You asked for {self.path.replace('&', '&amp;')} with {self.headers.get('Cookie')}<p>EOF".encode())

    def do_POST(self):
        self.answer(b"<p>posted " + self.rfile.read(int(self.headers["Content-Length"])))


class Browser:
    def __init__(self, vm, site):
        self.vm, self.site, self.mouse = vm, site, Mouse(vm)

    def part(self, name):
        self.vm.send(f"cat /windows/Browser/{name}contents")
        out = (self.vm.wait("planpi:", 90) + self.vm.wait("> ")).encode("latin1").decode("utf8", "replace").replace("\r", "")
        return out.split("\n", 1)[1].rpartition("planpi:")[0]

    def drawn(self, kind):
        """The lines of one kind in what the page looks like: "text" or "picture"."""
        text = self.part("page/")
        self.top = int(re.search(r"^top: (\d+)", text, re.M).group(1)) if "\ntop: " in text else 0
        text = text.replace("\xa0", " ")
        return [line.split(" ", 6 if kind == "text" else 5)[1:] for line in text.split("\n") if line.startswith(kind + " ")]

    def rows(self):
        """[(y, [(x, x after it, text)])]: the texts beside each other."""
        rows = {}
        for x, y, size, font, _, text in self.drawn("text"):
            x, y = int(x), int(y)
            y = next((o for o in (y, y - 1, y + 1, y - 2, y + 2) if o in rows), y)
            rows.setdefault(y, []).append((x, x + width(text, font, int(size)), text))
        return [(y, sorted(rows[y])) for y in sorted(rows)]

    def page(self):
        """The text on the page, about as it stands there."""
        out = []
        for _, pieces in self.rows():
            line, end = "", None
            for x, after, text in pieces:
                gap = 0 if end is None else x - end
                line += " " * (0 if gap < 2 else max(1, round(gap / 8))) + text
                end = after
            out.append(line)
        return "\n".join(out) + "\n"

    def ready(self, timeout=60):
        end = time.time() + timeout
        time.sleep(0.4)
        while "Reload" not in self.part("again/"):
            if time.time() > end:
                raise AssertionError("still loading: " + self.part("status/"))
            time.sleep(0.3)
        return self.page()

    def type_address(self, text):
        """With the mouse and the keyboard."""
        self.mouse.click(500, 84)
        self.vm.keys("end", *["backspace"] * len(self.part("address/").rpartition("\n")[2].strip()))
        names = {"/": "slash", ".": "dot", ":": "shift-semicolon", " ": "spc", "-": "minus", "?": "shift-slash", "=": "equal"}
        self.vm.keys(*[names.get(c, c) for c in text], "ret")

    def go(self, path, timeout=60):
        """The quick way: any program may write to the files of a window."""
        url = path if "://" in path or path == "start" else self.site + path
        self.vm.run(f"/go.py {url}")
        return self.ready(timeout)

    def on_screen(self, x, y):
        return 11 + int(x), 40 + 24 + 38 + int(y) - self.top

    def picture(self):
        """The middle of the first picture."""
        x, y, w, h, _ = (int(n) if n.isdigit() else n for n in self.drawn("picture")[0])
        return self.on_screen(x + w // 2, y + h // 2)

    def field(self, number=0):
        """The middle of a field to type in, and its name."""
        name = sorted(set(re.findall(r"\b(field\d+)/", self.vm.run("ls /windows/Browser/page"))), key=lambda n: int(n[5:]))[number]
        text = self.part(f"page/{name}/")
        n = {k: int(re.search(rf"^{k}: (\d+)", text, re.M).group(1)) for k in ("x", "y", "width", "height")}
        self.drawn("text")
        return *self.on_screen(n["x"] + n["width"] // 2, n["y"] + n["height"] // 2), name

    def find(self, text):
        """Where a text on the page is on the screen, while it isn't scrolled."""
        for y, pieces in self.rows():
            for x, after, piece in pieces:
                if text in piece:
                    return self.on_screen(x + (after - x) * (piece.index(text) + len(text) / 2) / len(piece), y - 5)
        raise AssertionError(f"{text!r} isn't on the page: {self.page()}")


def images(vm, b, m):
    """The menu of the right button over pictures."""
    vm.put("/what.py", "import _image, sys, binascii\nd = open(sys.argv[1], 'rb').read()\ns = _image.size(d)\nprint('is', s, len(d), d[:4], binascii.crc32(d))\n"
           "if s: print('pixel', list(_image.ppm(d, 4, 4, 0)[-24:-21]))\n")

    def choose(picture, item):
        x, y, w, h = map(int, picture[:4])
        x, y = b.on_screen(x + w // 2, y + h // 2)
        m.move(x, y)
        m.command("mouse_button 2")
        m.command("mouse_button 0")
        time.sleep(0.6)
        if item is not None:
            m.click(x + 20, y + 4 + item * 24 + 12)
            time.sleep(1.5)

    def drawn(kind=""):
        return [p for p in b.drawn("picture") if p[4].startswith(kind)]

    vm.run("rm /home/downloads/red.png")
    b.go("/")
    vm.run("write /clipboard nothing")
    red = drawn()[0]
    choose(red, 0)
    out = vm.run("/what.py /clipboard")
    check("browser: Copy image", "is (64, 48, 'png')" in out and "pixel [250, 10, 10]" in out, out + b.part("status/"))
    original = out[out.index("is ("):]
    choose(red, 1)
    check("browser: Download image asks where", "Save as (Browser)/" in asked(vm) and "Choose where red.png goes" in b.part("status/"), b.part("status/"))
    check("browser: with a name", "\n/home/downloads" in vm.run("cat '/windows/Save as (Browser)/folder/contents'").replace("\r", "")
          and "\nred.png" in vm.run("cat '/windows/Save as (Browser)/path/contents'").replace("\r", ""))
    m.pixels()
    if "SHOTS" in os.environ:
        shutil.copy(vm.tmp.name + "/screen.ppm", os.environ["SHOTS"] + "/browser-save.ppm")
    vm.keys("ret")
    asked(vm, False)
    check("browser: and says so", "Saved as /home/downloads/red.png" in b.part("status/"), b.part("status/"))
    out = vm.run("/what.py /home/downloads/red.png")
    check("browser: Download image", original.split("\r")[0] in out, out + b.part("status/"))
    choose(red, 1)
    asked(vm)
    check("browser: a new name if there is one", "\nred 2.png" in vm.run("cat '/windows/Save as (Browser)/path/contents'").replace("\r", ""))
    vm.run("write '/windows/Browser/.save as' more")
    vm.run("write '/windows/Browser/save as' another.txt")
    time.sleep(1.5)
    check("browser: one at a time", "choose first" in b.part("status/") and "Save as (Browser) 2" not in vm.run("ls /windows"), b.part("status/"))
    vm.run("mkdir /home/kept")
    vm.run("python -c \"import window; window.change('/windows/Save as (Browser)/path', '/bin/red.png')\"")
    vm.keys("ret")
    time.sleep(1.5)
    out = vm.run("cat '/windows/Save as/a text/contents'")
    check("browser: not where programs may not write", "may not write there" in out and "red.png" not in vm.run("ls /bin"), out)
    vm.keys("ret")
    asked(vm)
    vm.run("python -c \"import window; window.change('/windows/Save as (Browser)/path', '/home/kept/mine.png')\"")
    vm.keys("ret")
    asked(vm, False)
    out = vm.run("/what.py /home/kept/mine.png")
    check("browser: anywhere in /home", original.split("\r")[0] in out and "Saved as /home/kept/mine.png" in b.part("status/"), out + b.part("status/"))
    choose(red, 1)
    asked(vm)
    check("browser: begins where the last one was", "\n/home/kept" in vm.run("cat '/windows/Save as (Browser)/folder/contents'").replace("\r", ""))
    vm.keys("esc")
    asked(vm, False)
    check("browser: or not at all", "Not saved" in b.part("status/") and "red.png" not in vm.run("ls /home/kept") and ".save" not in vm.run("ls -a /windows/Browser"), b.part("status/"))
    vm.run("write '/windows/Browser/.save as' evil")
    vm.run("write '/windows/Browser/save as' ../../bin/ls.py")
    asked(vm)
    check("browser: a name can't lead elsewhere", "\nbinls.py" in vm.run("cat '/windows/Save as (Browser)/path/contents'").replace("\r", ""), vm.run("cat '/windows/Save as (Browser)/path/contents'"))
    vm.keys("esc")
    asked(vm, False)
    vm.run("rm /tmp/saved-in")
    choose(red, 2)
    b.ready()
    check("browser: Open image", "/red.png" in b.part("address/") and len(drawn()) == 1, b.part("address/"))
    choose(drawn()[0], 0)
    m.click(26, 84)
    check("browser: and back", "One bold word" in b.ready())
    b.go("/new")
    vm.run("write /clipboard nothing")
    choose(drawn("p")[0], 0)
    out = vm.run("/what.py /clipboard")
    check("browser: a WebP is copied as PNG", "is (30, 20, 'png')" in out, out + b.part("status/"))
    choose(drawn("p")[0], 1)
    asked(vm)
    vm.keys("ret")
    asked(vm, False)
    out = vm.run("/what.py /home/downloads/blue.webp")
    check("browser: and downloaded as it is", "is (30, 20, 'webp')" in out, out)
    choose(drawn("s")[0], 0)
    out = vm.run("/what.py /clipboard")
    check("browser: a drawing in the page (SVG)", "is (60, 60, 'png')" in out and "pixel [255, 0, 0]" in out, out + b.part("status/"))
    choose(drawn("s")[0], 2)
    check("browser: that has no address", "without an address" in b.part("status/") and "/new" in b.part("address/"), b.part("status/"))
    vm.run("write /clipboard mine")
    vm.run("cp /home/downloads/red.png /windows/Browser/page/copied")
    time.sleep(2)
    check("browser: nothing gets on the clipboard without the menu", "mine" in vm.run("cat /clipboard"))
    choose(drawn("p")[0], None)
    m.click(700, 500)                               # beside the menu
    vm.run("cp /home/pictures/Sea.jpg /windows/Browser/page/copied")
    time.sleep(2)
    check("browser: nor when nothing was chosen", "mine" in vm.run("cat /clipboard"))
    choose(drawn("p")[0], 1)
    asked(vm)
    vm.keys("esc")
    asked(vm, False)
    vm.run("cp /home/pictures/Sea.jpg /windows/Browser/page/copied")
    time.sleep(2)
    check("browser: nor after another choice", "mine" in vm.run("cat /clipboard"))

    # into other programs
    b.go("/")
    choose(drawn()[0], 0)
    vm.run("/apps/writer.py &")
    time.sleep(3)
    vm.keys("ctrl-v")
    time.sleep(2)
    out = vm.run("ls /windows")
    folder = next(f for f in re.findall(r"folder +([^\r\n]+)/", out) if f not in ("Browser", "Terminal"))
    out = vm.run(f"grep picture '/windows/{folder}/text/contents'") + vm.run(f"ls '/windows/{folder}'")
    m.pixels()
    check("browser: pasted into the Writer", re.search(r"picture \d+ \d+ \d+ \d+ ", out), out)
    vm.keys("ctrl-z", "ctrl-z")
    vm.run(f"rm -r '/windows/{folder}'")
    vm.run("/apps/editor.py &")
    time.sleep(2)
    vm.keys("ctrl-v")
    time.sleep(1)
    out = vm.run("ps") + vm.run("cat /windows/Editor/status/contents")
    check("browser: the editor says that it is no text", "editor.py" in out and "picture, not text" in out, out)
    vm.run("rm -r /windows/Editor")
    time.sleep(1)
    vm.run("rm /clipboard")
    b.go("/")


def width(text, font, size):
    from PIL import ImageFont
    family, _, style = font.partition("-")
    key = font, size
    if key not in FONTS:
        FONTS[key] = ImageFont.truetype(f"/usr/share/fonts/truetype/liberation/Liberation{family.capitalize()}-"
                                        + {"": "Regular", "bold": "Bold", "italic": "Italic", "bold-italic": "BoldItalic"}[style] + ".ttf", size / 10)
    return FONTS[key].getlength(text)


FONTS = {}


def asked(vm, there=True):
    """Waits until the window that asks where a file goes is there, or gone."""
    for _ in range(30):
        shown = vm.run("ls /windows")
        if ("Save as (Browser)/" in shown) == there:
            break
        time.sleep(0.3)
    time.sleep(0.6 if there else 0.3)
    return shown


def browser(kernel):
    vm = VM(kernel, "128M")
    try:
        use(vm)
    finally:
        vm.close()


def copying(vm, b, m):
    """The hand over links, marking text, and the menu of the right button."""
    clipboard = lambda: vm.run("cat /clipboard").partition("cat /clipboard")[2].replace("\r", "").rpartition("planpi:")[0].strip()

    def menu(x, y, item=None):
        m.move(x, y)
        m.command("mouse_button 2")
        m.command("mouse_button 0")
        time.sleep(0.5)
        if item is not None:
            m.click(x + 20, y + 4 + item * 24 + 12)
            time.sleep(0.5)

    def shape(x, y):
        """Whether the pointer is a hand there: that has something left of the pixel that points."""
        m.move(x, y)
        time.sleep(1.5)
        pixel = m.pixels()[2]
        return all(pixel(x - 5 + i, y + 10) == 0 for i in (0, 4)) and pixel(x + 1, y + 1) == 0xFFFFFF

    link = b.find("second")
    word = b.find("bold")
    check("browser: a hand over a link", shape(*link))
    check("browser: an arrow over text", not shape(word[0], word[1] + 60) and not shape(500, 53))
    x, y = 300, 52                                  # on the blue title, where white can be seen
    m.move(x, y)
    time.sleep(0.6)
    pixel = m.pixels()[2]
    m.move(*word)
    time.sleep(0.6)
    without = m.pixels()[2]
    check("browser: nothing beside the arrow", all(pixel(x + i, y + j) == without(x + i, y + j) for i in range(12, 16) for j in range(20)) and pixel(x, y) == 0)
    vm.run("write /clipboard nothing")
    left = b.find("One")[0] - 14
    m.drag((left, word[1]), (word[0], word[1]), (b.find("word")[0] + 40, word[1]))
    vm.keys("ctrl-c")
    time.sleep(0.6)
    got = clipboard()
    check("browser: text marked with the mouse is copied", got.startswith("One bold word"), got)
    m.click(word[0], word[1], 2)
    vm.keys("ctrl-c")
    time.sleep(0.6)
    check("browser: a double click marks a word", clipboard() == "bold", clipboard())
    vm.run("write /clipboard nothing")
    menu(*word, 0)
    check("browser: Copy in the menu of the right button", clipboard() == "bold", clipboard())
    m.click(word[0], word[1] + 60)
    menu(*link, 1)                                  # after "Open in a new window"
    check("browser: the address of a link", clipboard() == b.site + "/second?x=1&y=2", clipboard())
    menu(*word, 0)
    vm.keys("ctrl-c")
    time.sleep(0.6)
    got = clipboard()
    check("browser: all of a page", "One bold word" in got and "alpha" in got and "\n" in got, got)
    vm.run("write /clipboard nothing")
    m.click(400, 40 + 24 + 6 + 13, 2)
    vm.keys("ctrl-c")
    time.sleep(0.6)
    check("browser: a double click on the address selects all of it", clipboard() == b.site + "/", clipboard())
    vm.run("write /clipboard nothing")
    menu(400, 40 + 24 + 6 + 13, 1)
    check("browser: and its menu copies it", clipboard() == b.site + "/", clipboard())
    check("browser: marking follows no link", "/second" not in b.part("address/"), b.part("address/"))
    m.click(*link)
    check("browser: a click still does", "/second" in b.ready())
    b.go("/")


def use(vm):
    site = f"http://10.0.2.2:{serve(Site)}"
    vm.put("/go.py", "import sys\nfrom window import change\nimport planpi\nchange('/windows/Browser/address', sys.argv[1])\n"
           "planpi.append('/windows/Browser/events', 'enter address\\n')\n")
    vm.run("write /secret do not show")
    vm.run("desktop")
    vm.run("cat /home/browser/settings > /saved")
    vm.run("write /home/browser/settings pictures: no")
    vm.run("/apps/browser.py start &")
    time.sleep(2)
    vm.keys("tab")
    time.sleep(1.5)
    alive = vm.run("ps")
    check("browser: a key on the start page, without images", re.search(r"user +browser.py", alive) and "Traceback" not in alive, alive)
    vm.run("rm -r /windows/Browser")
    time.sleep(1)
    vm.run("cp /saved /home/browser/settings")
    vm.run("/apps/browser.py start &")
    time.sleep(2)
    vm.put("/limits/much.py", "memory: 96\nread: /lib\n")
    for name in "much", "usual":
        vm.put(f"/{name}.py", "a = []\ntry:\n    while True:\n        a.append(bytearray(1 << 20))\nexcept MemoryError:\n    n = len(a)\n    a = None\n    print('had', n)")
    had = {name: int((re.search(r"had (\d+)", vm.run(f"/{name}.py")) or [0, 0])[1]) for name in ("much", "usual")}
    check("browser: more memory only for a program whose limits say so", 20 < had["usual"] <= 48 < had["much"] <= 96, str(had))
    vm.run("rm /much.py /usual.py /limits/much.py")
    b = Browser(vm, site)
    m = b.mouse
    text = b.ready()
    check("browser: start page with the bookmarks", "Bookmarks" in text and "Wikipedia" in text and "MicroPython" in text and "Βικιπαίδεια" in text, text)
    text = b.go("/")
    check("browser: refuses private addresses", "not a public address" in text and not seen, text)
    vm.run("mv /limits/apps/browser.py /limits/away")
    out = vm.run("/apps/browser.py 2>&1 &") + (time.sleep(1.5), vm.run("ls /windows"))[1]
    check("browser: runs in user mode", re.search(r" user +browser", vm.run("ps")), vm.run("ps"))
    check("browser: doesn't run without limits", "Browser 2" in out and "says what is in it" in vm.run("cat '/windows/Browser 2/a text/contents'"), out)
    vm.run("rm -r '/windows/Browser 2'")
    vm.run("mv /limits/away /limits/apps/browser.py")
    vm.put("/limits/apps/browser.py", "read: /lib /home/browser\nwrite: /home/browser\nadd: /home/downloads\nown: /windows\nnetwork: yes\nmemory: 96\n")
    text = b.go("/")
    check("browser: limits can't be changed while it runs", "not a public address" in text and not seen, text)
    m.click(1001, 53)
    time.sleep(1)
    out = vm.run("ps") + vm.run("ls /windows")
    check("browser: closes", "browser" not in out and "Browser" not in out, out)
    vm.run("/apps/browser.py start &")
    b.ready()
    b.type_address(site[7:].replace("10.0.2.2", "http://10.0.2.2"))
    text = b.ready()
    check("browser: a typed address", "One bold word and the second page." in text, text)
    check("browser: Greek", "Καλημέρα" in text)
    check("browser: no scripts, nothing invisible", "SCRIPT" not in text and "INVISIBLE" not in text and "color: red" not in text and "no scripts here" in text, text)
    check("browser: a table", re.search(r"Name +Number *\n *first +1 *\n *second +22", text), text)
    check("browser: lists and preformatted text", "1. alpha" in text and re.search(r"as   it\n *is", text), text)
    check("browser: title of the window", "title: Test & site - Browser" in b.part(""), b.part(""))
    check("browser: warns that it isn't encrypted", "NOT ENCRYPTED" in b.part("status/"), b.part("status/"))
    x, y = b.picture()
    _, _, pixel = m.pixels()
    check("browser: a picture", pixel(x, y) == 0xFA0A0A, hex(pixel(x, y)))
    headers = seen[0][1]
    check("browser: tells nothing about the user", set(headers) <= {"Host", "User-Agent", "Accept", "Accept-Encoding", "Accept-Language", "Connection"}, headers)
    check("browser: no cookies for pictures", all("Cookie" not in h for p, h in seen if p == "/red.png"))

    images(vm, b, m)
    text = b.go("/home/pictures")
    check("browser: pictures are asked for together", len(late) == 4 and max(late) - min(late) < 1.9, late)
    check("browser: the picture of the right size", [p for p, _ in seen if p.startswith("/wide/")] == ["/wide/100.png"], [p for p, _ in seen])
    _, _, pixel = m.pixels()
    there, files = b.drawn("picture"), vm.run("ls /windows/Browser/page")
    check("browser: all of them are shown", len(there) == 5 and all(p[4] in files for p in there), str(there) + files)
    b.go("/")
    before = len(seen)
    m.click(10 + 1 + 1000 - 278 + 40, 40 + 24 + 6 + 13)         # No images
    time.sleep(2)
    text = b.ready()
    check("browser: no images", "a red one" in text and ".ppm" not in vm.run("ls /windows/Browser/page") and "pictures: no" in vm.run("cat /home/browser/settings"), text)
    b.go("/home/pictures")
    check("browser: and none are asked for", not [p for p, _ in seen[before:] if "/late" in p or "/wide" in p or ".png" in p], seen[before:])
    b.go("/")
    m.click(10 + 1 + 1000 - 278 + 40, 40 + 24 + 6 + 13)
    time.sleep(2)
    b.ready()
    check("browser: and with images again", ".ppm" in vm.run("ls /windows/Browser/page") and "pictures: yes" in vm.run("cat /home/browser/settings"))
    vm.keys("f6")
    time.sleep(0.5)
    vm.keys(*"10.0.2.2:".replace(".", " dot ").replace(":", " shift-semicolon ").replace("10", "1 0").split(), *site.rpartition(":")[2], "slash", *"second", "ret")
    time.sleep(1)
    check("browser: F6 and another address", "You asked for /second" in b.ready() or "/second" in b.part("address/"), b.part("address/"))
    b.go("/")

    x, y, field = b.field()
    m.click(x, y)
    vm.keys("end", *["backspace"] * 3, *"new", "spc", "1")
    m.click(*b.find("Two"))
    time.sleep(0.7)
    check("browser: a list to choose from", "One\nTwo" in vm.run("cat /windows/Choose/options/contents").replace("\r", ""))
    m.click(400, 160 + 24 + 10, 2)
    time.sleep(0.7)
    m.click(*b.find("Go"))
    text = b.ready()
    check("browser: sends a form", "/form?q=new+1&h=hid&c=on&s=1 with session=abc" in text, text)
    m.click(26, 84)
    text = b.ready()
    check("browser: back", "One bold word" in text, text)
    m.click(*b.find("the second page"))
    text = b.ready()
    check("browser: a link", "You asked for /second?x=1&y=2 with session=abc" in text, text)
    m.click(26, 84)
    b.ready()
    m.click(58, 84)
    check("browser: forward", "You asked for /second" in b.ready())

    m.click(918, 84)                                # Bookmark
    time.sleep(0.8)
    vm.keys("ret")
    time.sleep(0.8)
    check("browser: a bookmark is a file", f"{site}/second?x=1&y=2" in vm.run("cat /home/browser/bookmarks/Second"), vm.run("ls /home/browser/bookmarks"))

    b.go("/long")
    vm.keys("end")
    time.sleep(0.6)
    vm.keys("tab", "ret")
    check("browser: End, Tab and Enter", "One bold word" in b.ready())
    m.click(26, 84)
    b.ready()
    top = b.part("page/").partition("top: ")[2]
    check("browser: back to where it was on the page", int(top.split()[0]) > 200, top[:20])
    b.go("/long#end")
    check("browser: a place on a page", int(b.part("page/").partition("top: ")[2].split()[0]) > 200)

    b.go("/download")
    m.click(984, 84)                                # Save
    asked(vm)
    vm.keys("ret")
    asked(vm, False)
    check("browser: a download goes to /home/downloads, whatever name it wants", "files.py" in vm.run("ls /home/downloads") and "calculator" in vm.run("ls /apps")
          and "gotcha" not in vm.run("cat /apps/files.py") and "import" in vm.run("cat /apps/files.py"), b.part("status/"))
    m.click(984, 84)
    asked(vm)
    vm.keys("ret")
    asked(vm, False)
    check("browser: and never over another", "files 2.py" in vm.run("ls /home/downloads"), vm.run("ls /home/downloads"))

    vm.run(f"/go.py {site}/lagging")
    time.sleep(3.6)
    shown = b.page()
    for _ in range(8):                          # looking further down meanwhile
        m.command("sendkey pgdn")
        time.sleep(0.7)
    text = b.ready(40)
    check("browser: styles that come after the first pictures", "early" in shown and "Lagging" in vm.run("cat /windows/Browser/contents"), (shown, vm.run("cat /windows/Browser/contents"), vm.run("ps"), text))
    m.command("sendkey home")
    time.sleep(0.7)
    check("browser: and are used then", "#00ff00" in b.part("page/").lower(), b.part("page/"))

    vm.run(f"/go.py {site}/slow")
    time.sleep(1.5)
    check("browser: loading", "Stop" in b.part("again/"))
    m.click(112, 84)
    text = b.ready(5)
    check("browser: stop", "Stopped" in b.part("status/"), b.part("status/"))
    check("browser: a circle of redirections", "in circles" in b.go("/circle"))
    check("browser: only the web", "only http: and https:" in b.go("/away"))
    check("browser: no files", "only http: and https:" in b.go("file:///secret"), b.page())

    del seen[:]
    text = b.go("/styled")
    check("browser: columns from a style sheet", 150 < b.find("Main")[0] - b.find("Side")[0] < 200 and "UNSEEN" not in text, text)
    x, y = b.find("Side")
    _, _, pixel = m.pixels()
    check("browser: colors", [pixel(x + 80, y), pixel(x + 400, y), pixel(x, y + 200)] == [0xFF0000, 0x00FF00, 0x204060], [hex(pixel(x + 80, y)), hex(pixel(x + 400, y)), hex(pixel(x, y + 200))])
    x, y = b.find("Go")
    check("browser: the color of a button", pixel(x - 13, y) == 0x0000FF, hex(pixel(x - 13, y)))
    paths = [p for p, _ in seen]
    check("browser: gets only the sheets it needs, without cookies", paths == ["/styled", "/a.css", "/b.css", "/spy.png"] and all("Cookie" not in h for p, h in seen if p != "/styled"), paths)
    m.click(846, 84)
    text = b.ready()
    check("browser: without the styles", "UNSEEN" in text and "background: #ffffff" in b.part("page/") and "Styled" in b.part("look/"), b.part("page/"))
    m.click(846, 84)
    text = b.ready()
    check("browser: and with them again", "UNSEEN" not in text and "background: #204060" in b.part("page/"), b.part("page/"))
    m.click(*b.find("link"))
    check("browser: a link in a column", "You asked for /second" in b.ready(), b.page())
    text = b.go("/new")
    _, _, pixel = m.pixels()
    places = [b.on_screen(int(p[0]) + int(p[2]) // 2, int(p[1]) + int(p[3]) // 2) for p in b.drawn("picture")]
    colors = [pixel(*p) for p in places]
    near = lambda c, r, g, b: abs((c >> 16) - r) < 12 and abs((c >> 8 & 255) - g) < 12 and abs((c & 255) - b) < 12
    check("browser: WebP and SVG", len(colors) == 3 and near(colors[0], 20, 120, 200) and colors[1] == 0xFF0000 and colors[2] == 0x00FF00, [hex(c) for c in colors])
    check("browser: closed details", "More" in text and "INSIDE" not in text, text)
    m.click(*b.find("More"))
    time.sleep(1)
    check("browser: and open", "INSIDE" in b.page(), b.page())
    m.click(*b.find("label"))
    time.sleep(0.6)
    m.click(*b.find("Send"))
    text = b.ready()
    check("browser: a label belongs to its box", "/form?box=yes&t=two+lines" in text, text)
    b.go("/long")
    m.click(500, 400)
    vm.keys("pgdn")
    time.sleep(0.8)
    was = m.pixels()[2]
    lines = [was(x, 300) for x in range(20, 100)]
    check("browser: Page Down moves the page", len(set(lines)) > 1 and "top: 0" in b.part("page/"), b.part("page/")[:200])
    for name in NASTY_STYLES:
        start = time.time()
        text = b.go("/ugly/" + name, 150)
        check(f"browser: hostile style sheet: {name} ({time.time() - start:.1f} s)", "shown" in text and "after" in text and "do not show" not in text, text[:1000])

    for name in NASTY:
        start = time.time()
        text = b.go("/" + name, 150)
        want = {"deep": "at the bottom", "lists": "innermost", "tables": "inside", "wide": "cell", "spans": "next", "image": "after", "word": "after", "tags": "w0 w1", "file": "/secret"}.get(name, "shown")
        check(f"browser: hostile page: {name} ({time.time() - start:.1f} s)", want in text and "do not show" not in text, text[:1000])
    b.go("/seethrough")
    time.sleep(1)
    files = re.findall(r"p\d+-\S+\.ppm", vm.run("ls /windows/Browser/page"))
    check("browser: a see-through picture doesn't hide what is under it", "#123456" in b.part("page/") and len(files) == 1 and "20x20" in files[0], str(files) + b.part("page/"))
    start = time.time()
    text = b.go("/bomb", 150)
    print(f"      the page of 200 MB: {time.time() - start:.1f} s")
    check("browser: a page that unpacks to 200 MB", "only the beginning" in b.part("status/") or "too large" in text, b.part("status/") + text[:300])
    check("browser: still works", "One bold word" in b.go("/"))
    copying(vm, b, m)
    m.click(981, 53)                                # maximize
    time.sleep(1.5)
    check("browser: in the whole screen", "maximized: yes" in b.part("") and "One bold word" in b.ready())
    out = vm.run("ps")
    check("browser: the system is fine", "desktop" in out and "browser" in out and "do not show" in vm.run("cat /secret"), out)


if __name__ == "__main__":
    browser(sys.argv[1])
