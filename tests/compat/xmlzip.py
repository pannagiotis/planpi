# xml.etree, zipfile, sys.
import xml.etree.ElementTree as E
r = E.fromstring('<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "y">]><a x="1" y=\'&lt;&#65;"\'>t<b/>tail<!-- c --><c:d xmlns:c="urn:q" c:z="2">é&amp;<![CDATA[<raw>]]></c:d></a>')
print(r.tag, r.attrib, r.text, [(e.tag, e.attrib, e.text, e.tail) for e in r], E.tostring(r), r.find("b").tail, r.findall(".//{urn:q}d")[0].text)
for bad in "<a>", "<a></b>", "<a/><b/>", "a", "", "<a x=1/>", "<a>&nope;</a>", "<a>&</a>", "<a x='1' x='2'/>", "<a><!-- -- --></a>", "<q:a/>":
    try: E.fromstring(bad); print("BAD", bad)
    except E.ParseError as e: print("ParseError", e.position[0])
t = E.Element("p", k='a"<'); t.text = "x>y"; E.SubElement(t, "q").tail = "\u20ac"; print(E.tostring(t), E.tostring(t, encoding="unicode"), E.tostring(E.fromstring("<a><b>1</b></a>"), method="text"))
E.indent(r); print(E.fromstringlist(["<a>", "b</a>"]).text)
def f(a, b=1, *, c=2): pass
print(f.__defaults__, f.__kwdefaults__, (lambda: 1).__defaults__)
import sys, builtins, struct; print("builtins" in sys.modules, struct.calcsize("P") in (4, 8))
class D(dict): pass
d = D(a=1); print(list(dict.items(d)), dict.get(d, "a"))

import sys
print(hasattr(sys, "nonsense"), sys.flags.optimize, sys.getfilesystemencoding(), sys.float_info.max)
sys.excepthook = 5; print(sys.excepthook); sys.mine = 1; print(sys.mine, hasattr(sys, "_x"))
import urllib.request; print(urllib.request.__spec__.name, urllib.request.__spec__.parent, urllib.request.__package__)

import zipfile, io
b = io.BytesIO()
with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("a/b.txt", "hello " * 100); z.writestr("ü.txt", b"\0\1"); z.writestr("e", b""); z.writestr(zipfile.ZipInfo("s"), "stored")
    with z.open("w", "w") as f: f.write(b"later")
for y in (b, io.BytesIO(b"front" + b.getvalue())):
    with zipfile.ZipFile(y) as z:
        print(z.namelist(), z.read("a/b.txt") == b"hello " * 100, z.read("ü.txt"), z.read("e"), z.read("s"), z.open("w").read(), z.testzip(), z.getinfo("s").file_size, z.getinfo("s").compress_size)
for bad in b"", b"PK", bytes(100):
    try: zipfile.ZipFile(io.BytesIO(bad)); print("BAD")
    except zipfile.BadZipFile: print("BadZipFile")

import pathlib, textwrap, io, html.parser, os.path
P = pathlib.PurePosixPath
p = P("/a/b.tar.gz")
print(p.parts, p.name, p.suffix, p.suffixes, p.stem, p.parent, [str(q) for q in p.parents], p.with_name("c"), p.with_suffix(".x"), p.relative_to("/a"), p.is_relative_to("/b"), p.match("*.gz"), p.joinpath("..", "/z"), P("a") / "b" == P("a//b/"), P(""), P("a") < P("b"), repr(p), hash(p) == hash(P("/a/b.tar.gz")), P("x/y").is_absolute(), P(".bashrc").suffix, P("/").name == "")
for f in lambda: P("/a").relative_to("/b"), lambda: P("/").with_name("x"), lambda: P("a").with_suffix("x"):
    try: f(); print("BAD")
    except ValueError: print("ValueError")
print(textwrap.TextWrapper(width=20, initial_indent="* ").wrap("the quick brown fox jumps over the lazy dog"), textwrap.dedent("  a\n   b\n"), textwrap.shorten("hello big world", 12), textwrap.indent("a\n\nb", "> "))
class H(html.parser.HTMLParser):
    def handle_starttag(self, tag, attrs): print("start", tag, attrs)
    def handle_endtag(self, tag): print("end", tag)
    def handle_data(self, data): print("data", repr(data))
    def handle_comment(self, data): print("comment", data)
H().feed("<!doctype html><a href='x?a=1&amp;b' b>t &lt; &eacute;<br/></a><!-- c --><p class=q>end</p>")
w = io.BytesIO(); t = io.TextIOWrapper(w, "utf-8"); t.write("é\n"); t.flush(); print(w.getvalue())
print(os.path.commonpath(["/a/b/c", "/a/b/d"]), os.path.splitdrive("/a"), {range(3): 1}[range(0, 3)])
