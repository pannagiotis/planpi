# urllib.parse, html, socket and errors, compared with CPython
import errno, html, os, socket
from urllib.parse import *

urls = ["http://a/b/c/d;p?q", "https://user:pw@Host.example:8080/a/b?x=1&y=2#frag", "//host/path", "/only/path", "file:///etc/x", "mailto:a@b.c", "a:b", "http://h",
        "http://h?q", "http://h#f", "http://[::1]:80/x", "", "?q", "#f", "path/with:colon", "HTTP://UPPER/Case", "http://h/a;b;c?d", "http:///x", "1http://x"]
for u in urls:
    s = urlsplit(u)
    print(u, tuple(s), s.hostname, s.port, s.username, s.password, s.geturl())
    p = urlparse(u)
    print(tuple(p), p.geturl(), urldefrag(u)[0], urldefrag(u)[1])

base = "http://a/b/c/d;p?q"
for u in ("g:h g ./g g/ /g //g ?y g?y #s g#s g?y#s ;x g;x g;x?y#s . ./ .. ../ ../g ../.. ../../ ../../g ../../../g /./g /../g g. .g ./../g ./g/. "
          "g/./h g/../h http:g http://x/../y g?y/../x").split() + [""]:
    print(u, urljoin(base, u))
for b, u in (("http://a", "b"), ("http://a/", "../b"), ("", "x"), ("x/y", "z"), ("http://a/b?c", "#d"), ("https://a/b", "http://c")):
    print(b, u, urljoin(b, u))

for t in "a b", "é/ü&=+", "~_-.!*'()", b"\xff\x00 a", "100%", "Αθήνα":
    print(quote(t), quote_plus(t), quote(t, safe=""), unquote(quote(t)) == t)
print(unquote("%41%zz%C3%A9%ff%4"), unquote_plus("a+b%2B"), unquote_to_bytes("%00a%GG"))
print(urlencode({"a": 1, "b c": "d&e"}), urlencode([("x", [1, 2])], doseq=True), urlencode([("x", [1, 2])]))
print(parse_qsl("a=1&b=&c&d=x+y%20z&a=2"), parse_qs("a=1&a=2&b=", keep_blank_values=True))

for t in ("&amp;&lt;&gt;&quot;&#39;&#x27;", "&eacute;&Eacute;&nbsp;&hellip;", "&#0;&#x110000;&#55296;", "&nosuch; & &; &#; &#x;", "&#65&#66;", "&#8364;&euro;&#128;", "a&ampb", "&amp x", "&copy 2020", "x"):
    print(ascii(html.unescape(t)))
print(html.escape("<a href='x'>\"&"), html.escape("\"'", quote=False))

print(socket.inet_aton("10.0.2.15"), socket.inet_ntoa(b"\x01\x02\x03\x04"), socket.htons(80), socket.ntohl(1), socket.gethostbyname("127.0.0.1"))
print([(a[1] == socket.SOCK_STREAM, a[4]) for a in socket.getaddrinfo("127.0.0.1", 80, socket.AF_INET, socket.SOCK_STREAM)])
for n in (1, 2, 3, 11, 13, 17, 20, 21, 32, 103, 104, 110, 111, 5, 28):
    print(n, type(OSError(n, "x")).__name__, type(OSError(n)).__name__, OSError(n, "x").errno)


class Own(OSError):
    pass


print(type(Own(2, "x")).__name__)
s = socket.socket()
try:
    s.settimeout(2)
    s.connect(("127.0.0.1", 1))
except OSError as e:
    print(type(e).__name__, e.errno == errno.ECONNREFUSED)
s.close()
try:
    s.send(b"x")
except OSError as e:
    print("closed", e.errno)
