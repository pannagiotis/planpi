# Must print the same in CPython and in Plan Π.
import re

def t(p, s, f=0):
    try:
        r = re.compile(p, f)
    except re.error as e:
        print(repr(p), "error"); return
    out = []
    for m in r.finditer(s):
        out.append((m.span(), m.groups(), m.lastindex))
    print(repr(p), out, r.findall(s), r.split(s))
    m = r.match(s); n = r.fullmatch(s)
    print("  ", m and m.regs, n and n.regs, r.sub("<\\g<0>>", s))

for p, s in [("a*", "baac"), ("x*", "abxd"), ("a|b|", "abc"), ("(a|ab)(c|bcd)(d*)", "abcd"), ("(a+|b)*", "ab"),
             ("(a*)*", "b"), ("(a*)+", "b"), ("(?:a|b)*c", "ababc"), (r"(\w+)\s\1", "the the cat"), (r"\bfoo\b", "foo food foo."),
             ("^a", "aa\na"), ("a$", "a\na\n"), (r"\Aa|a\Z", "aXa"), ("[^a-c]+", "abcdefa"), ("[]a]+", "]a]b"), ("[^]]", "]a"),
             (r"[\w-]+", "ab-c d"), ("[a-]+", "a-b"), ("a{2,3}", "aaaaaa"), ("a{2}", "aaaaa"), ("a{,2}", "aaa"), ("a{2,}?", "aaaa"),
             ("a{x}", "a{x}"), ("a{", "a{"), ("(ab){2,3}", "abababab"), ("(ab)??c", "abc"), ("(a|b){0}c", "abc"), (".*?b", "aabab"),
             ("(?=a)\\w", "ba"), ("(?!a)\\w", "ba"), ("(?<=a)b", "abb"), ("(?<!a)b", "abb"), ("(?<=(a))b", "ab"), ("(?<=ab|cd)x", "abxcdx"),
             ("(?<=a+)b", "ab"), ("(?>a+)ab", "aaab"), ("a++a", "aaa"), ("(?P<x>a)(?P=x)", "aab"), ("(a)?(?(1)b|c)", "abc"),
             ("(a)(?#comment)b", "ab"), ("(?i:A)b", "abAB"), ("(?i)abc", "ABC"), ("(?s).", "\n"), ("(?m)^.", "a\nb"), ("(?x) a b # c", "ab"),
             ("(", "a"), (")", "a"), ("*", "a"), ("a**", "a"), ("[", "a"), ("[b-a]", "a"), ("\\", "a"), (r"\q", "a"), ("(?P<1>a)", "a"), ("(?P<a>.)(?P<a>.)", "a"),
             (r"\2(a)", "a"), ("(a\\1)", "a"), ("(?z)", "a"), ("a(?i)b", "ab"), (r"\x41\u0042\t\101", "AB\tA"), ("é+", "ééa é"), (r"\w+", "naïve Ωmega λ1 x"),
             (r"[α-ω]+", "αβγ abc ω"), (r"\d+(?:\.\d*)?", "1 2.5 3."), (r"(\d+)-(\d+)?", "1-2 3-"), ("((a)|b)*", "ab"), ("(?:(a)|b)*", "ab"),
             (r"\W+", "a, b"), (r"\S+", " a  b "), (r"[\d\s]+", "1 2a"), (r"[^\d]", "1a"), ("(x+x+)+y", "xxxxxxxxy"), (r"\B.", "ab c"), ("(?:)*a", "a"), ("$", "ab\n"),
             ("(?:a?b?)*c", "abac"), ("(a?)*?b", "aab"), ("(?=(a+))a*b\\1", "baaabac"), ("(a(b)?)+", "aba"), ("(?:x|(y)){2}", "yx"), ("^*", "a"), ("(?P<n>a", "a")]:
    t(p, s)
t("AbC", "aBc", re.I); t("[a-c]+", "ABCD", re.I); t("^b$", "a\nb\nc", re.M); t("a.b", "a\nb", re.S); t("ÀΩ", "àω", re.I); t(r"[^x]", "xX", re.I)
t(r"\w+", "aé b", re.A); t(""" (\\d+) \\  # number
   [ ] ? """, "12  3 ", re.X)
print(re.findall(b"[a-z]+", b"ab \xff cd"), re.sub(b"a", b"\\0b"[1:], b"xax"), re.split(b",", b"a,b"))
print(re.sub(r"(\w)(?P<n>\d)?", r"\2\n\g<n>|\1\\", "a1 b"), re.sub("a", lambda m: m.group().upper(), "banana", 2), re.subn("a", "", "banana"))
print(re.split("(,)|;", "a,b;c", 1), re.split("", "abc"), re.escape("a.b*c d-é_"), re.escape(b"a+"))
m = re.search(r"(?P<first>\w+) (?P<second>\w+)?", "?? héllo wörld !")
print(m, m.groupdict(), m["first"], m.group(1, "second"), m.start(2), m.end("first"), m.span(), m.pos, m.endpos, m.string, m.lastgroup, m.expand(r"\2 \g<first>"), bool(m))
p = re.compile("^b|c"); print(p.search("abc", 1), p.match("abc", 2), p.findall("abcbc", 1, 3), p.pattern, p.groups, p.flags, p, re.compile("a", re.I | re.M))
for f in (lambda: m.group(3), lambda: m["zz"], lambda: re.sub("a", r"\1", "a"), lambda: re.sub("a", r"\q", "a"), lambda: re.match("a", b"a"), lambda: re.match(b"a", "a"), lambda: re.sub("a", r"\g<z>", "a")):
    try: print(f())
    except (IndexError, re.error, TypeError) as e: print(type(e).__name__)
print(len(re.findall("(a|b)*c", "ab" * 20000 + "c")), len(re.sub(r"\s+", " ", "a  b " * 3000)))
