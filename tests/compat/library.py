# The modules that Plan Π has in /lib. Each part is on its own, so that one failure does not hide the others.
parts = []
def part(f):
    parts.append(f)
    return f

@part
def operators():
    import operator as op
    print(op.itemgetter(1, 0)("ab"), op.attrgetter("real", "imag")(3), op.methodcaller("split", ",", maxsplit=1)("a,b,c"))
    a = [1]; b = op.iadd(a, [2]); print(a is b, op.concat("a", "b"), op.countOf([1, 2, 1], 1), op.indexOf("abc", "c"), op.truth([]), op.not_(0))

@part
def maths():
    import math
    print(math.gcd(12, 18, -27), math.lcm(4, 6), math.isqrt(10**40 + 7), math.comb(50, 25), math.perm(10, 3), math.prod([1.5, 2, 3]))
    print(math.fsum([0.1] * 10), math.hypot(3, 4), math.hypot(1, 1, 1), math.dist((1, 2), (4, 6)), math.log(8, 2), math.log(10**400), math.log2(8), math.log1p(1e-10))
    print(math.ulp(1.0), math.nextafter(1.0, 2.0), math.remainder(7, 4), math.exp2(3), math.factorial(20), math.floor(-2.5), math.ceil(2.1), math.trunc(-3.7))
    for f in (lambda: math.sqrt(-1), lambda: math.isqrt(-1), lambda: math.factorial(-1)):
        try: f()
        except ValueError as e: print("ValueError")

@part
def heaps():
    import heapq
    h = [5, 3, 8, 1]; heapq.heapify(h)
    print(heapq.heapreplace(h, 4), heapq.heappushpop(h, 9), sorted(h), heapq.nlargest(2, [3, 1, 2]), heapq.nsmallest(2, ["bb", "a", "ccc"], key=len))
    print(list(heapq.merge([1, 4, 7], [2, 5], [3])), list(heapq.merge([7, 4], [5, 2], reverse=True)))

@part
def enums():
    from enum import Enum, IntEnum, StrEnum, Flag, IntFlag, auto, unique
    class Color(Enum):
        RED = 1
        GREEN = auto()
        BLUE = auto()
        ROJO = 1
        def hot(self): return self is Color.RED
    print(Color.RED, repr(Color.GREEN), Color(3), Color["BLUE"], [c.name for c in Color], len(Color), Color.ROJO is Color.RED, Color.RED.hot())
    print(Color.RED in Color, isinstance(Color.RED, Color), Color.RED == 1, {Color.RED: "r"}[Color(1)], list(Color.__members__), f"{Color.BLUE}")
    try: Color(9)
    except ValueError as e: print(str(e).replace("enums.<locals>.", ""))
    try: Color["X"]
    except KeyError as e: print("KeyError", e)
    class N(IntEnum):
        A = 1
        B = 2
    print(N.A, repr(N.B), N.A + 1, N.A < N.B, N.B == 2, sorted([N.B, N.A]), 5 + N.B, [10, 20, 30][N.B], f"{N.B:03d}", int(N.B), N(2) is N.B, max(N.A, N.B))
    class S(StrEnum):
        X = auto()
        Y = "why"
    print(S.X, repr(S.Y), S.X == "x", S.Y.upper(), "-".join([S.X, S.Y]), S("why") is S.Y)
    class T(str, Enum):
        P = "p"
    print(T.P == "p", T.P.value, repr(T.P), T("p"))
    class Perm(Flag):
        R = auto()
        W = auto()
        X = auto()
        RW = R | W
    p = Perm.R | Perm.X
    print(p, repr(p), Perm.R in p, Perm.W in p, bool(p & Perm.W), Perm.RW, ~Perm.R, [x.name for x in Perm.RW], Perm(0))
    class I(IntFlag):
        A = 1
        B = 4
    print(I.A | I.B, repr(I.A | I.B), (I.A | I.B) + 1, I.A | 4 == I.A | I.B)
    class Planet(Enum):
        EARTH = (5.97e24, 6.37e6)
        MARS = (6.42e23, 3.39e6)
        def __init__(self, mass, radius): self.mass = mass; self.radius = radius
        @property
        def g(self): return round(6.67e-11 * self.mass / self.radius ** 2, 2)
    print(Planet.EARTH.g, Planet.MARS.value, Planet((6.42e23, 3.39e6)))
    A = Enum("A", "ONE TWO"); print(list(A), A.TWO.value)
    try:
        @unique
        class U(Enum):
            A = 1
            B = 1
    except ValueError as e: print("not unique", "B -> A" in str(e))

@part
def data_classes():
    import builtins
    def print(*a): builtins.print(*[str(x).replace("data_classes.<locals>.", "") for x in a])
    from dataclasses import dataclass, field, asdict, astuple, replace, fields, FrozenInstanceError, is_dataclass, KW_ONLY
    from typing import ClassVar, List
    @dataclass
    class P:
        x: int
        y: int = 2
        tags: List[str] = field(default_factory=list)
        count: ClassVar[int] = 7
        def total(self): return self.x + self.y
    p = P(1); q = P(1, 2, ["a"])
    print(p, q, p == P(1), p != q, p.total(), P.count, p.tags is not P(1).tags, asdict(q), astuple(q), replace(q, x=9), [f.name for f in fields(P)])
    try: P()
    except TypeError: print("TypeError")
    @dataclass(frozen=True, order=True)
    class V:
        a: int
        b: str = field(default="z", compare=False)
    print(V(1) < V(2), sorted([V(3), V(1)]), hash(V(1)) == hash(V(1, "q")), {V(1): 5}[V(1)])
    try: V(1).a = 2
    except FrozenInstanceError as e: print(e)
    @dataclass
    class C(P):
        z: float = 0.5
        inner: P = None
        def __post_init__(self): self.w = self.x * 2
    c = C(3, inner=P(4)); print(c, c.w, asdict(c), is_dataclass(C))
    @dataclass
    class K:
        a: int
        _: KW_ONLY
        b: int = 3
    print(K(1, b=2))
    try: K(1, 2)
    except TypeError: print("TypeError")
    try:
        @dataclass
        class Bad:
            x: list = []
    except ValueError as e: print("ValueError")

@part
def fraction():
    from fractions import Fraction as F
    print(F(1, 3) + F(1, 6), F("3/4"), F("0.125"), F(0.5), F(7, -14), F(3, 2) ** 2, F(1, 3) * 3 == 1, F(7, 2) // 1, F(-7, 2) % 2, 1 / F(2, 3), 2 - F(1, 2), F(1, 3) < 0.5)
    print(repr(F(22, 7)), float(F(1, 4)), int(F(-7, 2)), round(F(5, 2)), F(3.141592653589793).limit_denominator(100), F(1, 2) + 0.25, sum([F(1, i) for i in range(1, 5)]))

@part
def stats():
    import statistics as s
    print(s.mean([1, 2, 3, 4]), s.mean([1, 2, 3]), s.mean([0.1, 0.2, 0.3]), s.median([3, 1, 2]), s.median([1, 2, 3, 4]), s.mode("aabbb"), s.multimode("aabb"), s.fmean([1, 2]))
    print(s.stdev([1.5, 2.5, 4]), s.pstdev([1, 2, 3]), s.variance([1, 2, 3, 4]), s.pvariance([1, 2, 3, 4]), s.quantiles(range(1, 12)), s.harmonic_mean([40, 60]), s.correlation([1, 2, 3], [3, 5, 9]))
    try: s.mean([])
    except s.StatisticsError as e: print(e)

@part
def randoms():
    import random
    random.seed(42)
    print(random.random(), random.randint(1, 100), random.randrange(0, 1000, 7), random.choice("abcdef"), random.getrandbits(70), random.uniform(1, 5))
    x = list(range(10)); random.shuffle(x); print(x, random.sample(range(1000), 6), random.sample(x, 3), random.choices("ab", k=5), random.choices("abc", [1, 5, 1], k=5))
    print(random.gauss(0, 1), random.normalvariate(0, 1), random.expovariate(2), random.triangular(0, 1, 0.3), random.randrange(10**30))
    r = random.Random("seed"); print(r.random(), r.randbytes(5)); t = r.getstate(); a = r.random(); r.setstate(t); print(a == r.random())

@part
def hashes():
    import hashlib
    for n in ("md5", "sha1", "sha224", "sha256", "sha384", "sha512"):
        h = hashlib.new(n, b"abc" * 50); h.update(b"x"); print(n, h.hexdigest(), h.digest_size, h.name)
    print(hashlib.md5(b"").hexdigest(), hashlib.sha256("é".encode()).hexdigest()[:16])

@part
def tables():
    import csv, io
    b = io.StringIO()
    w = csv.writer(b); w.writerow(["a", 1, 2.5, None, 'q"x', "c,d", "two\nlines"]); w.writerows([[1, 2], [""]])
    print(repr(b.getvalue()))
    print(list(csv.reader(io.StringIO(b.getvalue(), newline=""))))
    print(list(csv.reader(["x;y;'z;1'", "", "1; 2"], delimiter=";", quotechar="'", skipinitialspace=True)))
    print(list(csv.DictReader(io.StringIO("n,v\na,1\nb,2,3\nc\n"))))
    b = io.StringIO(); w = csv.DictWriter(b, ["n", "v"], lineterminator="\n"); w.writeheader(); w.writerow({"n": 1}); print(repr(b.getvalue()))

@part
def strings():
    import string
    print(string.capwords("hello big  world"), string.Template("$a ${b}c $$ $d").safe_substitute(a=1, b=2), string.Template("$x").substitute({"x": 5}))
    try: string.Template("$x").substitute()
    except KeyError as e: print("KeyError", e)

@part
def abstract():
    from abc import ABC, abstractmethod, ABCMeta
    class A(ABC):
        @abstractmethod
        def f(self): ...
        @property
        @abstractmethod
        def p(self): ...
    class B(A):
        def f(self): return 1
    class C(B):
        p = 3
    for k in (A, B):
        try: k()
        except TypeError as e: print("TypeError", k.__name__)
    print(C().f(), C().p, isinstance(C(), A), issubclass(C, A))
    class D(metaclass=ABCMeta):
        @abstractmethod
        def g(self): ...
    try: D()
    except TypeError as e: print("TypeError")

@part
def functions():
    import functools
    @functools.lru_cache(maxsize=2)
    def f(x): "doc"; return x * 2
    f(1); f(2); f(1); f(3); f(2); print(f.cache_info(), f.__name__, f.__doc__)
    @functools.cache
    def fib(n): return n if n < 2 else fib(n - 1) + fib(n - 2)
    print(fib(60), functools.partial(int, base=2)("101"), functools.reduce(lambda a, b: a * b, [1, 2, 3], 4))
    @functools.singledispatch
    def show(x): return "object"
    @show.register(int)
    def _(x): return "int"
    @show.register(list)
    def _(x): return "list"
    print(show(1), show("a"), show([]), show(True))
    class A:
        n = 0
        @functools.cached_property
        def v(self): self.n += 1; return self.n
    a = A(); print(a.v, a.v, a.n)
    print(sorted([3, 1, 2], key=functools.cmp_to_key(lambda a, b: b - a)))

@part
def contexts():
    import contextlib, io
    b = io.StringIO()
    with contextlib.redirect_stdout(b): print("hidden", 1)
    print(repr(b.getvalue()))
    with contextlib.suppress(KeyError): {}[1]
    @contextlib.contextmanager
    def m():
        try: yield 1
        except ValueError: print("caught")
    with m(): raise ValueError
    class T:
        def close(self): print("closed")
    with contextlib.closing(T()): pass

@part
def typed():
    from typing import NamedTuple, TypedDict, Optional, Union, Generic, TypeVar, Callable, Any, get_type_hints
    class P(NamedTuple):
        x: int
        y: int = 5
        def s(self): return self.x + self.y
    p = P(1); print(p, p.x, p[1], p.s(), p == (1, 5), p._replace(y=7), p._asdict(), P._fields, isinstance(p, tuple)); a, b = p; print(a, b)
    class M(TypedDict, total=False):
        a: int
    print(M(a=1), M(a=1) == {"a": 1})
    T = TypeVar("T")
    class Box(Generic[T]):
        def __init__(self, v: T) -> None: self.v = v
    print(Box(3).v, Box[int](4).v, get_type_hints(P)["x"] is int)
    def f(x: Optional[int], y: "Union[int, str]", z: Callable[[int], Any] = None) -> list[int] | None: return x
    print(f(1, 2))

@part
def files():
    import os, glob, tempfile, shutil, pathlib
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(d + "/a/b")
        for n in ("x.txt", "a/y.txt", "a/b/z.txt", "a/b/q.py"): open(d + "/" + n, "w").write(n)
        cut = len(d)
        print(sorted([p[cut:] for p in glob.glob(d + "/*")]), sorted([p[cut:] for p in glob.glob(d + "/**/*.txt", recursive=True)]), [p[cut:] for p in glob.glob(d + "/a/?.txt")])
        print(sorted([str(p)[cut:] for p in pathlib.Path(d).rglob("*.py")]), sorted([(r[cut:], sorted(ds), sorted(fs)) for r, ds, fs in os.walk(d)]))
        p = pathlib.Path(d) / "a" / "n.tar.gz"; p.write_text("hé"); print(p.read_text(), p.name, p.suffix, p.stem, p.exists(), p.parent.name, p.with_suffix(".x").name)
    print(os.path.exists(d))
    with tempfile.NamedTemporaryFile("w+") as f: f.write("abc"); f.seek(0); print(f.read(), os.path.exists(f.name))
    print(os.path.exists(f.name))

@part
def addresses():
    from urllib.parse import urlparse, urlsplit, quote, unquote, urlencode, parse_qs, urljoin, quote_plus
    u = urlparse("http://me:pw@Host.com:80/a/b;p?q=1&r=a+b#frag")
    print(u, u.hostname, u.port, u.username, u.geturl())
    print(quote("a b/ü&"), unquote("a%20b%C3%BC"), urlencode({"a": 1, "b": "x y"}), urlencode({"a": [1, 2]}, doseq=True), parse_qs("a=1&a=2&b=x+y"), quote_plus("a b&"))
    for x in ("c", "../c", "/c", "?q", "http://o/p", "../../../c", "./"): print(urljoin("http://h/a/b/d", x), end=" ")
    print()

@part
def iterators():
    import itertools as i
    print(list(i.chain("ab", [1])), list(i.product("ab", repeat=2))[:3], list(i.permutations([1, 2, 3], 2)), list(i.combinations("abc", 2)), list(i.combinations_with_replacement("ab", 2)))
    print(list(i.accumulate([1, 2, 3])), list(i.accumulate([1, 2, 3], lambda a, b: a * b, initial=2)), [(k, list(g)) for k, g in i.groupby("aabbc")], list(i.islice(i.count(5, 2), 1, 4)), list(i.zip_longest("ab", "c", fillvalue="-")))
    print(list(i.takewhile(lambda x: x < 3, [1, 2, 3, 1])), list(i.dropwhile(lambda x: x < 3, [1, 2, 3, 1])), list(i.starmap(pow, [(2, 3)])), list(i.compress("abc", [1, 0, 1])), list(i.pairwise([1, 2, 3])), list(i.batched("abcde", 2)), list(i.repeat(1, 2)), list(i.islice(i.cycle("ab"), 3)))
    a, b = i.tee([1, 2]); print(list(a), list(b), list(i.filterfalse(None, [0, 1])), list(i.chain.from_iterable(["ab", "c"])))

@part
def dates():
    from datetime import datetime, date, timedelta, timezone
    d = datetime(2024, 2, 29, 13, 5, 9)
    print(d, repr(d), d.isoformat(), d + timedelta(days=1, hours=12), d.weekday(), d.strftime("%Y-%m-%d %H:%M:%S %a %b %j"), (date(2024, 12, 25) - date(2024, 1, 1)).days, d.date(), timedelta(seconds=3661), d.replace(year=2023, day=1) < d)
    print(datetime.fromisoformat("2024-01-02T03:04:05"), datetime.strptime("03/04/2021 10:20", "%d/%m/%Y %H:%M"), timedelta(days=-1, seconds=5), timedelta(1.5).total_seconds(), datetime(2024, 1, 1, tzinfo=timezone.utc).isoformat())

@part
def others():
    import struct, base64, binascii, textwrap, copy, io, pprint, bisect, types, array, zlib
    print(struct.unpack("<hIq", struct.pack("<hIq", -2, 7, -9)), struct.calcsize("<bhl"), base64.b64encode(b"hi there"), base64.b64decode("aGk="), base64.urlsafe_b64encode(b"\xff\xfe"), base64.b32encode(b"hi"), binascii.hexlify(b"\x01\xff"), binascii.crc32(b"abc"), zlib.crc32(b"abc"))
    print(textwrap.shorten("the quick brown fox", 12), textwrap.indent("a\nb", "> "), types.SimpleNamespace(a=1), array.array("i", [1, 2]), bisect.insort)if 0 else print(textwrap.shorten("the quick brown fox", 12), textwrap.indent("a\nb", "> "), array.array("i", [1, 2]))
    l = [3]; bisect.insort(l, 1); print(l, types.SimpleNamespace(a=1, b="x"))
    z = zlib.compress(b"a" * 1000); print(zlib.decompress(z) == b"a" * 1000, len(z) < 100)
    pprint.pprint({"b": [1, 2], "a": "x"})

for f in parts:
    print("--", f.__name__)
    try: f()
    except Exception as e: print("FAILED", type(e).__name__, e)

print("-- pprint")
import pprint
x = {"name": "x" * 30, "list": list(range(40)), "deep": [{"a": (1,), "b": "y" * 50}, {"c": {3, 1, 2}}], 5: None}
del x[5]
pprint.pprint(x); pprint.pprint(x, compact=True, width=60); pprint.pp({"b": 1, "a": 2}); print(pprint.pformat(x, depth=1), pprint.pformat([1, 2], indent=4))
