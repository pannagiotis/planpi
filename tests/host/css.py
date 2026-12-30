"""The browser's page engine (_web, in C), run by Plan Π's Python on this computer with the memory
checkers on: exact results, attacks, and then N random pages with style sheets, which must
neither fail nor take long nor give anything that isn't a drawing. tests/host/build.sh comes first."""
import os, random, re, subprocess, sys, tempfile

root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, root + "/tests")
from browser import NASTY, NASTY_STYLES

# This part runs in Plan Π's Python: cases are (page, sheet or None, width, seed); prints what became of each.
INSIDE = """
import _web, _image, random, re, sys, time
fonts = _web.Fonts([open(f"/lib/fonts/{f}{s}.font", "rb").read() for f in ("sans", "serif", "mono") for s in ("", "-bold", "-italic", "-bold-italic")])
LINE = re.compile("fill -?[0-9]+ -?[0-9]+ [0-9]+ [0-9]+ #[0-9a-f]+( [0-9]+)?$|text -?[0-9]+ -?[0-9]+ [0-9]+ [a-z-]+ #[0-9a-f]+ .|picture -?[0-9]+ -?[0-9]+ [0-9]+ [0-9]+ [ps][-0-9a-fx]+[.]ppm$|new$|hand -?[0-9]+ -?[0-9]+ [0-9]+ -?[0-9]+ ")
def late():
    if time.ticks_diff(time.ticks_ms(), begun) > 30000:
        raise TimeoutError
def use(p, r):
    "Everything the browser does with a page."
    h = p.layout(1000, 500, False, False)
    assert 0 <= h < 1 << 26, h
    for turn in range(3):
        text = p.drawing()
        for line in text.split("\\n"):
            assert not line or LINE.match(line), line[:200]
        change = False
        for number, address, node, w, y in p.pictures(0, 1 << 26) + p.unsized():
            change |= p.picture(number, *r.choice([(0, 0), (30, 40), (3000, 2), (1, 1)]))
        for name, number, w, h, ww, hh, x, y, back in p.shots(0, 1 << 26)[:300]:
            assert 0 < w <= ww and 0 < h <= hh and 0 <= x <= ww - w and 0 <= y <= hh - h, name
            if number < 0 and w * h < 100000:
                data, a, b = p.svg(-number)
                try: _image.ppm(data, ww, hh, back, (x, y, w, h), a, b)
                except ValueError: pass
        for node, x, y, w, h, kind in p.fields(): assert w >= 0 and h >= 0
        links = p.links()
        for node, y in links[:20]:
            p.drawing(node); p.tag(node); p.text(node); p.about(node); p.on(node); p.get(node, "href")
            if p.tag(node) == "select": [p.on(o[0], True) for o in p.options(node)[:3]]
            elif p.tag(node) in ("input", "summary"): p.on(node, True)
            if p.form(node) >= 0: p.inputs(p.form(node))
        p.hit(r.randrange(1000), r.randrange(3000)); p.find("z"); p.find("<main>"); p.background(); p.info()
        p.layout(r.choice([60, 300, 1000]), 500, turn == 1, turn == 1)
for data, sheet, width, seed in CASES:
    begun = time.ticks_ms()
    try:
        p = _web.Page(data, fonts, late)
        early = seed is not None and seed % 2       # shown before the styles are there, and used while they come
        if early: p.layout(width + seed % 3, 500, False, False)
        for _ in range(5):
            missing = p.sheets(width, 500)
            if not missing: break
            if early: use(p, random.Random(seed))
            for n, a in missing:
                p.sheet(n, sheet)
                if early: use(p, random.Random(seed))
        h = p.layout(width, 500, False, False)
        out = p.drawing(), h, p.background()
        if seed is not None:
            use(p, random.Random(seed))
            out = "fine"
        p.close()
    except MemoryError:
        out = "no room"
    except Exception as e:
        out = "FAILED " + repr(e)
    print("RESULT", repr((out, time.ticks_diff(time.ticks_ms(), begun))))
"""


def run(cases):
    """What became of each case; a crash counts for the first one that has no result."""
    with tempfile.NamedTemporaryFile("w", suffix=".py") as f:
        f.write("CASES = " + repr(cases) + INSIDE.replace("\\\\n", "\\n"))
        f.flush()
        r = subprocess.run([root + "/build/host/python", f.name], cwd=root, capture_output=True, env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
    out = [eval(line[7:]) for line in r.stdout.decode("utf-8", "replace").split("\n") if line.startswith("RESULT ")]
    if len(out) < len(cases):
        out += [("CRASHED " + r.stderr.decode("utf-8", "replace")[:3000] + r.stdout.decode("utf-8", "replace")[-300:], 0)] + run(cases[len(out) + 1:])
    return out


failed = 0


def check(name, good, *more):
    global failed
    if not good:
        failed += 1
        print("FAIL ", name, *more)


LINK = b"<link rel=stylesheet href=s>"


def things(drawing):
    """[(kind, x, y, w or size, h or font, color, text)]"""
    out = []
    for line in drawing.split("\n"):
        w = line.split(" ", 6)
        if w[0] == "text":
            out.append(("text", int(w[1]), int(w[2]), int(w[3]), w[4], w[5], w[6]))
        elif w[0] == "fill":
            out.append(("fill", int(w[1]), int(w[2]), int(w[3]), int(w[4]), w[5], w[6] if len(w) > 6 else ""))
    return out


R, B = "#cc0000", "#0000cc"
COLORS = (
        ("the last of equals", "<p>T", "p{color:#00c}p{color:#c00}", R), ("class over name", "<p class=a>T", ".a{color:#c00}p{color:#00c}", R),
        ("id over class", "<p class=a id=b>T", "#b{color:#c00}.a.a.a{color:#00c}", R), ("important", "<p id=b>T", "p{color:#c00!important}#b{color:#00c}", R),
        ("attribute style", "<p style='color:#c00'>T", "p{color:#00c}", R), ("important over it", "<p style='color:#00c'>T", "p{color:#c00 !important}", R),
        ("inherited", "<div><p>T</div>", "div{color:#c00}", R), ("child", "<div><p>T</div>", "div>p{color:#c00}", R), ("not a child", "<div><ul><li>T</div>", "li{color:#c00}div>li{color:#00c}", R),
        ("beside", "<i>x</i><b>T</b>", "i+b{color:#c00}", R), ("after", "<i>x</i><u>y</u><b>T</b>", "i~b{color:#c00}i+b{color:#00c}", R),
        ("nth", "<p>x<p>T<p>y", "p{color:#00c}p:nth-child(2n){color:#c00}", R), ("last", "<p>x<p>y<p>T", "p:last-child{color:#c00}", R), ("not", "<p class=a>T", "p{color:#c00}p:not(.a){color:#00c}", R),
        ("is", "<p class=a>T", ":is(.a,.b){color:#c00}", R), ("where weighs nothing", "<p class=a>T", "p{color:#c00}:where(.a){color:#00c}", R),
        ("attribute", "<a href=x title=yes>T</a>", "a{color:#00c}a[title^=ye]{color:#c00}", R), ("hover never", "<p>T", "p{color:#c00}p:hover{color:#00c}", R),
        ("body's class", "<body class=dark><p>T", "body.dark p{color:#c00}", R), ("html's class", "<html class=no-js><body><p>T", ".no-js p{color:#c00}", R),
        ("variable", "<p>T", ":root{--c:#c00}p{color:var(--c)}", R), ("its other value", "<p>T", "p{color:var(--no,#c00)}", R), ("variable nearer", "<div><p>T</div>", ":root{--c:#00c}div{--c:#c00}p{color:var(--c)}", R),
        ("variable of a variable", "<p>T", ":root{--a:var(--b);--b:#c00}p{color:var(--a)}", R), ("wrong value ignored", "<p>T", "p{color:#c00;color:nonsense(3)}", R),
        ("comment", "<p>T", "p{/*color:#00c;*/color:#c00}", R), ("semicolon in quotes", "<p>T", "p::before{content:';}'}p{color:#c00}", R), ("escaped class", "<p class='a:b'>T", ".a\\:b{color:#c00}", R),
        ("rgb", "<p>T", "p{color:rgb(204 0 0)}", R), ("hsl", "<p>T", "p{color:hsl(0,100%,40%)}", R), ("inherit", "<div><a href=x>T</a></div>", "div{color:#c00}a{color:inherit}", R),
        ("wide enough", "<p>T", "p{color:#00c}@media screen and (min-width:900px){p{color:#c00}}", R), ("not a printer", "<p>T", "p{color:#c00}@media print{p{color:#00c}}", R),
        ("not dark", "<p>T", "p{color:#c00}@media (prefers-color-scheme:dark){p{color:#00c}}", R), ("supports", "<p>T", "@supports (display:grid){p{color:#c00}}@supports not (display:grid){p{color:#00c}}", R),
        ("layer", "<p>T", "@layer a,b;@layer a{p{color:#c00}}", R), ("after a broken rule", "<p>T", "@font-face{src:x}@keyframes a{from{color:#00c}}p{color:#c00}", R),
        ("font", "<font color=cc0000>T</font>", "p{}", R), ("weaker than any rule", "<font color=cc0000>T</font>", "font{color:#0000cc}", B),
        ("white on white can't be read", "<p>T", "p{color:#fff}", "#202428"), ("nor black on black", "<p>T", "p{background:#000;color:#111}", "#ffffff"), ("default on black", "<p>T", "body{background:#000}", "#ffffff"),
        ("under a sheet that is wrong", "<p>T", "}}}{{p{", "#202428"))
# at[text] is where it begins: (x, y of the line)
PLACES = (
    ("flex", "<div class=f><p>one<p>two</div>", ".f{display:flex;gap:16px}p{margin:0}", lambda at, t: at["one"] == (0, at["two"][1]) and 38 < at["two"][0] < 48),
    ("a button that is flex says its name", "<input type=submit value=Send class=f>", ".f{display:inline-flex;height:40px;align-items:center}", lambda at, t: "Send" in at and 20 < at["Send"][1] < 40),
    ("a list to choose from that is flex", "<select class=f><option>one<option>two</select>", ".f{display:inline-flex}", lambda at, t: "one" in at and "two" not in at),
    ("a line after a page in it", "<iframe src=x width=200 height=80></iframe><p>after", "", lambda at, t: 80 <= at["after"][1] < 125 and "[frame]" not in t),
    ("the last at the right", "<div class=f><p>one<p class=r>two</div>", ".f{display:flex;width:160px}p{margin:0}.r{margin-left:auto}", lambda at, t: 128 < at["two"][0] < 140),
    ("space between", "<div class=f><p>one<p>two</div>", ".f{display:flex;width:160px;justify-content:space-between}p{margin:0}", lambda at, t: 128 < at["two"][0] < 140 and at["one"][0] == 0),
    ("column", "<div class=f><p>one<p>two</div>", ".f{display:flex;flex-direction:column}p{margin:0}", lambda at, t: at["one"][0] == at["two"][0] == 0 and at["two"][1] > at["one"][1] + 10),
    ("grid", "<div class=g><b>a</b><b>b</b><b>c</b></div>", ".g{display:grid;grid-template-columns:80px 80px}", lambda at, t: at["b"] == (80, at["a"][1]) and at["c"][0] == 0 and at["c"][1] > at["a"][1]),
    ("areas", "<div class=g><p class=x>x<p class=y>y</div>", ".g{display:grid;width:160px;grid-template-areas:'y x'}.x{grid-area:x}.y{grid-area:y}p{margin:0}", lambda at, t: at["y"][0] == 0 and at["x"] == (80, at["y"][1])),
    ("float", "<p class=r>side<p>" + "word " * 9, ".r{float:right;width:40px;margin:0}p{margin:0}body{width:200px}", lambda at, t: at["side"][0] == 160 and at["word word word word"][0] == 0),
    ("cells", "<div class=t><b>a</b><b>b</b></div>", ".t{display:table}b{display:table-cell;width:40px}", lambda at, t: at["b"] == (40, at["a"][1])),
    ("at the right, not wider than it needs", "<div class=f><p class=r>ab</div>", ".f{display:flex;width:160px;justify-content:flex-end}p{margin:0;max-width:120px}", lambda at, t: 138 < at["ab"][0] < 146),
    ("hidden in all ways", "<p>T<p class=a>1<p class=b>2<p class=c>3<p class=d>4<p class=e>5", ".a{display:none}.b{visibility:hidden}.c{position:absolute;left:-9999px}"
     ".d{position:absolute;clip:rect(0 0 0 0)}.e{height:0;overflow:hidden}", lambda at, t: list(at) == ["T"]),
    ("in the middle", "<p>ab", "p{width:80px;text-align:center}", lambda at, t: 29 < at["ab"][0] < 33), ("capitals", "<p>ab", "p{text-transform:uppercase}", lambda at, t: "AB" in at),
    ("no marks", "<ul><li>a<li>b</ul>", "ul{list-style:none;padding:0;margin:0}", lambda at, t: list(at) == ["a", "b"] and at["a"][0] == 0),
    ("before", "<p>a", "p:before{content:'\\201C'}", lambda at, t: any("\u201c" in k for k in at)), ("not from an icon font", "<p>a", "p:before{content:'\\e601'}", lambda at, t: list(at) == ["a"]),
    ("absolute", "<div><b>x</b></div>", "div{position:relative;width:200px;height:100px}b{position:absolute;right:0;bottom:0;width:50px;height:20px;background:#c00}", lambda at, t: ("fill", 150, 80, 50, 20, "#cc0000", "") in t),
    ("percent", "<div><b>x</b></div>", "div{width:300px}b{display:block;width:50%;height:30px;background:#c00}", lambda at, t: ("fill", 0, 0, 150, 30, "#cc0000", "") in t),
    ("border-box", "<b>x</b>", "b{display:block;box-sizing:border-box;width:100px;height:50px;padding:10px;background:#c00}", lambda at, t: ("fill", 0, 0, 100, 50, "#cc0000", "") in t and at["x"][0] == 10),
    ("round", "<b>x</b>", "b{display:block;width:100px;height:50px;border-radius:9px;background:#c00}", lambda at, t: ("fill", 0, 0, 100, 50, "#cc0000", "9") in t),
    ("glass", "<b>x</b>", "b{display:block;width:100px;height:50px;background:rgba(204,0,0,.5)}", lambda at, t: ("fill", 0, 0, 100, 50, "#cc000080", "") in t),
    ("margins that become one", "<p>a<p>b", "p{margin:20px 0;line-height:20px}", lambda at, t: at["b"][1] - at["a"][1] == 40),
    ("calc", "<b>x</b>", "b{display:block;width:calc(100% - 2 * 50px);height:calc(1em + 4px);font-size:16px;background:#c00}", lambda at, t: ("fill", 0, 0, 900, 20, "#cc0000", "") in t),
    ("table", "<table cellspacing=0 cellpadding=0><tr><td width=100>a<td>b<tr><td colspan=2>c</table>", "p{}", lambda at, t: at["b"] == (100, at["a"][1]) and at["c"][0] == 0),
    ("inside fourteen others", "<div>" * 40 + "T" + "</div>" * 40, "div{display:flex}", lambda at, t: "T" in at),
    ("a small heading", "<h1>T</h1>", "h1{font-size:12px}", lambda at, t: t[0][3] == 120 and t[0][4] == "sans-bold" or t[0][4] == "serif-bold" and t[0][3] == 120),
)
cases = [(LINK + data.encode(), ("body{margin:0}" + style).encode(), 1000, None) for _, data, style, *_ in COLORS + PLACES]
results = run(cases)
for (name, _, _, want), (got, _) in zip(COLORS, results):
    ink = next((t[5] for t in things(got[0]) if t[0] == "text" and "T" in t[6]), None) if isinstance(got, tuple) else got
    check("css: " + name, ink == want, ink, want)
for (name, _, _, good), (got, _) in zip(PLACES, results[len(COLORS):]):
    t = things(got[0]) if isinstance(got, tuple) else []
    at = {i[6].strip(): i[1:3] for i in t if i[0] == "text"}
    try:
        ok = good(at, t)
    except (KeyError, IndexError):
        ok = False
    check("layout: " + name, ok, got)

PROPS = "-webkit-box-orient -webkit-line-clamp -webkit-mask -webkit-mask-image align-items align-self all aspect-ratio background background-color background-image background-position background-repeat background-size block-size border border-bottom border-bottom-color border-bottom-style border-bottom-width border-collapse border-color border-left border-left-color border-left-style border-left-width border-radius border-right border-right-color border-right-style border-right-width border-spacing border-style border-top border-top-color border-top-style border-top-width border-width bottom box-sizing clear clip clip-path color column-gap content display fill flex flex-basis flex-direction flex-flow flex-grow flex-shrink flex-wrap float font font-family font-size font-style font-weight gap grid grid-area grid-auto-flow grid-auto-rows grid-column grid-column-end grid-column-gap grid-column-start grid-gap grid-row grid-row-end grid-row-gap grid-row-start grid-template grid-template-areas grid-template-columns grid-template-rows height inline-size inset inset-block inset-block-end inset-block-start inset-inline inset-inline-end inset-inline-start justify-content justify-items justify-self left line-clamp line-height list-style list-style-type margin margin-block margin-block-end margin-block-start margin-bottom margin-inline margin-inline-end margin-inline-start margin-left margin-right margin-top mask mask-image max-height max-inline-size max-width min-height min-width n object-fit opacity order overflow overflow-x overflow-y padding padding-block padding-block-end padding-block-start padding-bottom padding-inline padding-inline-end padding-inline-start padding-left padding-right padding-top place-content place-items place-self position right row-gap text-align text-decoration text-decoration-line text-indent text-overflow text-transform top transform translate vertical-align visibility white-space width z-index".split()
# ---- random ones ----
props=sorted(PROPS); vals="0 auto none 1px -5px 99999999px 1e30px 50% 100% -100% 3em 10vw calc(1px+2em) calc((((1px)))) calc(1/0) var(--a) var(--b,red) red #fff #12345678 rgb(1,2,3) inherit initial flex grid block inline inline-block inline-flex table-cell table contents left right both absolute fixed hidden repeat(999999999,1fr) repeat(auto-fill,1px) minmax(0,1fr) 1fr 'a_b' 'a_b'_'a_c' span_99999 1/-1 -5 center space-between column wrap pre nowrap uppercase solid 1px_solid_red url(x) \"\\e601\" \"text\" counter(x) min-content 0/0".split()
sels="* a p div td tr table li ul :root body html .x .y #z :first-child :nth-child(2n+1) :nth-child(0n) :not(.x) :not(:not(a)) :is(a,p) [href] [class*=\"x\"] ::before :before :after >a +p ~div".split()


def rnd(r):
    out=[]
    for _ in range(r.randrange(1,40)):
        s=",".join("".join(r.choice(sels)+r.choice(["",""," ",">","+","~"]) for _ in range(r.randrange(1,6))) for _ in range(r.randrange(1,3)))
        d=";".join(r.choice(props+["--a","--b","width","display","float","display","margin"])+":"+" ".join(r.choice(vals).replace("_"," ") for _ in range(r.choice([1,1,1,2,3,4])))+r.choice(["","","!important"]) for _ in range(r.randrange(1,7)))
        b=s+"{"+d+"}"
        if r.random()<.1: b="@media "+r.choice(["(min-width:1px)","print","not all","(1px<width<9999px)","((","screen and","(min-width:calc(1px*(2)))"])+"{"+b+"}"
        out.append(b)
    return "".join(out).encode()
def gridcss(r):
    L=lambda: r.choice(["1fr","2fr","100px","30%","auto","minmax(100px,1fr)","minmax(0,2fr)","min-content","10em","repeat(3,1fr)","repeat(auto-fill,minmax(120px,1fr))","0"])
    A=lambda: r.choice(["1","2","3","-1","span 2","span 3","auto","foo","7"])
    o=[]
    for c in ("div",".x",".y","ul","p","li","span","h1","a"):
        if r.random()<.6:
            o.append(c+"{display:"+r.choice(["grid","flex","inline-flex","grid","flex","inline-block","table-cell","list-item","contents","flow-root"])+";grid-template-columns:"+" ".join(L() for _ in range(r.randrange(1,5)))
              +r.choice(["",";grid-template-areas:'p q q' 'p r r'",";grid-template:'p q' 'r r' / 1fr 2fr"])+";grid-column:"+A()+r.choice(["","/"+A()])+";grid-row:"+A()+r.choice(["","/"+A()])
              +r.choice(["",";grid-area:p",";grid-area:q",";grid-area:1/2/3/4"])+";flex:"+r.choice(["1","0 0 50%","none","2 1 100px","auto"])+";flex-wrap:"+r.choice(["wrap","nowrap"])+";gap:"+r.choice(["0","20px","5% 1em"])
              +";justify-content:"+r.choice(["center","space-between","space-around","space-evenly","flex-end","normal"])+";align-items:"+r.choice(["center","stretch","flex-end","start"])+";margin:"+r.choice(["0","0 auto","auto 0 0 auto","9px"])
              +";background:"+r.choice(["red","#eee","none","linear-gradient(to right,#123 0%,blue)"])+";float:"+r.choice(["none","none","left","right"])+";width:"+r.choice(["auto","50%","200px","30em"])+";border-"+r.choice(["top","left","bottom"])+":1px solid"+";order:"+r.choice("0012")+";flex-direction:"+r.choice(["row","row","row-reverse","column"])+";max-width:"+r.choice(["none","100px","50%"])+";padding:"+r.choice(["0","10px","1em 2em"])+"}")
    return "".join(o).encode()
def small(r):
    t=[]
    for _ in range(r.randrange(3,60)):
        t.append(r.choice(["<div class=x>","<div class=y id=z>","</div>","<p>","<a href=#a>","</a>","<table>","<tr>","<td colspan=3>","<td rowspan=2>","</table>","<ul>","<li>","</ul>","<span class=y>","</span>","<h1>","</h1>","<img src=a width=50 height=50>","<img src=b>","<form>","<input>","<button>b</button>","<select><option>a</select>","<pre>","</pre>","<br>","<hr>","<center>","</center>"]))
        t.append(r.choice(["word ","some more words here ","x"*200,"","\n","Ελληνικά "]))
    return "".join(t).encode()

ATTACKS = {
    "rules": (b"<div class=a>" * 50, b"".join(b"div div div .a%d div{color:red}" % i for i in range(20000))),
    "not": (b"<div class=a>" * 500, (b"div:not(" * 4 + b"div div div .z" + b")" * 4 + b"{color:red}") * 50),
    "variables": (b"<p>x", b":root{--a:x;" + b"".join(b"--%c:" % (98 + i) + b"var(--%c) " % (97 + i) * 200 + b";" for i in range(20)) + b"} p{color:var(--u)}"),
    "circle": (b"<p>x", b":root{--a:var(--b);--b:var(--a)}p{width:var(--a)}"),
    "flex": (b"<div style='display:flex'>" * 55 + b"x y", b"p{}"),
    "grid": (b"<div class=a>q" * 55, b".a{display:grid;grid-template-columns:1fr 1fr 1fr}"),
    "spans": (b"<div class=g>" + b"<p>x" * 3000, b".g{display:grid;grid-template-columns:repeat(60,1fr)} p{grid-column:span 60;grid-row:span 1000}"),
    "floats": (b"<p class=f>x" * 8000, b".f{float:left;width:30%}"),
    "padding": (b"<div class=p>x</div>" * 5000, b".p{padding:99999px;margin:99999px;height:99999px;background:red}"),
    "brackets": (b"<p>x", b"p{width:" + b"calc(" * 5000 + b"1px" + b")" * 5000 + b"}" + b"{" * 50000),
    "media": (b"<p>x", b"@media (color){" * 3000 + b"p{color:red}"),
}


SVGS = ["<svg width=20 height=20><path d='M1 1L9 9z'/></svg>", "<svg viewBox='0 0 9 9'><use href='#s'/></svg>", "<svg><symbol id=s><g transform='scale(1e9)'><circle r=9e9 /></g></symbol></svg>", "<svg", "<svg viewBox='0 0 0 0' width=1e9><rect width=100% height=100% stroke-width=1e9 stroke=red /></svg>"]


def grown(r):
    """A random page with the things of newer pages."""
    page = small(r)
    for _ in range(r.randrange(5)):
        i = r.randrange(len(page) + 1)
        page = page[:i] + r.choice(SVGS + ["<main>", "<details><summary>s</summary>x</details>", "<picture><source srcset='a 1x'><img src=c></picture>", "<noscript><img src=d></noscript>", "<label>l<input type=checkbox></label>", "<textarea>t</textarea>",
                                           "<style>p{color:red", "<!--", "<template>", "<img data-src=q>", "<base href=x>", "\0", "\udcff"]).encode("utf-8", "surrogateescape") + page[i:]
    return page


count = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
hostile = [("attack " + n, d, s) for n, (d, s) in ATTACKS.items()] + [("page " + n, d, None) for n, d in NASTY.items()] + [("sheet " + n, b"<div><div><div><p>shown <span>words</span><p>after</div></div></div>", s) for n, s in NASTY_STYLES.items()]
results = run([(LINK + d, s, 1000, 1) for _, d, s in hostile])
for (name, _, _), (got, took) in zip(hostile, results):
    check("css: " + name, got in ("fine", "no room") and took < 25000, got, took)
slowest = 0
for start in range(0, count, 200):
    cases = []
    for i in range(start, min(start + 200, count)):
        r = random.Random(i)
        cases.append((LINK + grown(r), r.choice([rnd, gridcss, lambda r: gridcss(r) + rnd(r)])(r), r.choice([100, 300, 1000, 1024]), i))
    for i, (got, took) in enumerate(run(cases), start):
        slowest = max(slowest, took)
        check(f"css: random page {i}", got in ("fine", "no room") and took < 25000, got, took)
print(f"{len(COLORS) + len(PLACES)} exact ones, {len(hostile)} attacks and {count} random pages with style sheets (the slowest took {slowest} ms): {failed} failures")
sys.exit(failed > 0)
