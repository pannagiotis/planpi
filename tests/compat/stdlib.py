# Run by both CPython and Plan Π; the output must be the same.
import os, sys, time, random, itertools, functools, shutil, json, re, textwrap, datetime, math, io, copy, contextlib, bisect, operator, heapq, string
from collections import Counter, defaultdict, OrderedDict, namedtuple, deque, ChainMap
from typing import List, Optional, Dict

p = os.path
for args in [("a", "b"), ("a/", "b"), ("a", "/b"), ("", "b"), ("a", "")]:
    print(p.join(*args), end=" ")
print()
for s in ["/a/b.txt", "a", "/", "a/b/", "x.tar.gz", ".hidden", "/a//b/../c/./d", "../../x", ""]:
    print(p.split(s), p.splitext(s), p.normpath(s), p.basename(s), p.dirname(s))
print(p.relpath("/a/b/c", "/a/d"), p.commonprefix(["abc", "abd"]), p.isabs("/x"))

base = "/tmp/planpi_compat" if sys.platform != "planpi" else "/compat"
if p.exists(base):
    shutil.rmtree(base)
os.makedirs(base + "/one/two")
os.makedirs(base + "/one/two", exist_ok=True)
try:
    os.makedirs(base + "/one/two")
except OSError as e:
    print("exists", e.errno)
os.chdir(base)
with open("f.txt", "w") as f:
    print("hello", file=f)
    f.writelines(["a\n", "b\n"])
    print(f.write("ünï"), f.closed)
print(f.closed, p.getsize("f.txt"), p.isfile("f.txt"), p.isdir("one"))
with open("f.txt", encoding="utf-8") as f:
    print(f.readline(), [l for l in f])
with open("f.txt", "r+") as f:
    f.seek(2)
    f.write("LL")
    f.seek(0)
    print(f.read(5), f.tell())
with open("f.txt", "ab") as f:
    f.write(b"\x00\xff")
print(open("f.txt", "rb").read()[-3:])
for mode in ("x", "q", "rw"):
    try:
        open("f.txt", mode)
    except (OSError, ValueError) as e:
        print(type(e).__name__)
for bad in (lambda: open("no/such"), lambda: open("one"), lambda: os.rmdir("one"), lambda: os.remove("nope"),
            lambda: os.listdir("nope"), lambda: os.mkdir("one"), lambda: os.rmdir("f.txt")):
    try:
        bad()
    except OSError as e:
        print("OSError", e.errno, end="; ")
print()
shutil.copy("f.txt", "one/two")
shutil.copytree("one", "copy")
os.rename("one/two/f.txt", "g.txt")
print(sorted(os.listdir()), sorted((a, sorted(b), sorted(c)) for a, b, c in os.walk(".")))
os.chdir("/")
shutil.rmtree(base)
print(p.exists(base))

t = time.gmtime(1700000000)
print(t.tm_year, t.tm_mon, t.tm_mday, t[3:6], t.tm_wday, t.tm_yday)
print(time.strftime("%Y-%m-%d %H:%M:%S %a %A %b %B %j %p %I %y %%", t))
print(datetime.date(2024, 2, 28) + datetime.timedelta(days=2), datetime.datetime(2024, 1, 2, 3, 4, 5).isoformat())
a = time.monotonic(); time.sleep(0.05); print(0.049 < time.monotonic() - a < 0.5)

x = list(range(20)); random.shuffle(x); print(sorted(x) == list(range(20)))
print(len(set(random.sample(range(100), 10))), set(random.choices("ab", [1, 0], k=5)), 0 <= random.random() < 1, random.randint(3, 3))

it = itertools
print(list(it.product("ab", range(2))), list(it.permutations([1, 2, 3], 2)), list(it.combinations("abcd", 2)))
print(list(it.chain([1], [2, 3])), list(it.chain.from_iterable(["ab", "c"])), list(it.islice(it.count(5, 2), 1, 8, 3)))
print([(k, list(g)) for k, g in it.groupby("aabbbc")], list(it.zip_longest("abc", "x", fillvalue="-")), list(it.accumulate([1, 2, 3, 4])))
print(list(it.takewhile(lambda x: x < 3, range(9))), list(it.dropwhile(lambda x: x < 3, range(6))), list(it.pairwise("abc")), list(it.repeat(1, 2)))
print([list(z) for z in it.tee([1, 2])], list(it.starmap(pow, [(2, 3), (3, 2)])), list(it.combinations_with_replacement("ab", 2)))

print(functools.reduce(lambda a, b: a * b, [1, 2, 3, 4]), functools.partial(pow, 2)(5))
print(sorted([3, 1, 2], key=functools.cmp_to_key(lambda a, b: b - a)))

@functools.lru_cache(maxsize=None)
def fib(n): return n if n < 2 else fib(n - 1) + fib(n - 2)
print(fib(80))

c = Counter("mississippi")
print(c.most_common(2), c["z"], sum(c.values()), dict(c + Counter("ms")), dict(c - Counter("iiiiss")))
d = defaultdict(list)
for w in "one two three four".split(): d[len(w)].append(w)
print(dict(d), len(d), 9 in d, sorted(d), sorted(d.items()))
print(ChainMap({"a": 1}, {"a": 2, "b": 3})["b"], deque([1, 2, 3], 2), OrderedDict([("z", 1), ("a", 2)]).popitem())
P = namedtuple("P", "x y")
print(P(1, 2), P(1, y=2)._replace(x=5), P(3, 4)._asdict())

print(json.dumps({"a": [1, 2.5, None, True, "ü\n"]}), json.loads('{"k": [1, -2e3, "\\u00e9"]}'))
print(re.findall(r"\d+", "a1b22c333"), re.sub(r"(\w)(\d)", r"\2\1", "a1 b2"), re.match(r"(\w+)-(\w+)", "ab-cd").groups(), re.split(r"[,;]", "a,b;c"))
print(textwrap.fill("the quick brown fox jumps", 10), textwrap.dedent("  a\n   b"))
print(copy.deepcopy([1, [2, {3: 4}]]), bisect.bisect([1, 3, 5], 3), operator.itemgetter(1)([5, 6]), string.ascii_lowercase[:3])
h = [5, 1, 4]; heapq.heapify(h); print(heapq.heappop(h), heapq.heappushpop(h, 0))

@contextlib.contextmanager
def cm():
    print("in"); yield 7; print("out")
with cm() as v: print(v)
b = io.StringIO(); print("x", 1, sep="-", file=b); print(repr(b.getvalue()))

class V:
    def __init__(self, x: int, y: Optional[int] = None) -> None: self.x, self.y = x, y
    def __eq__(self, o): return self.x == o.x
    def __lt__(self, o): return self.x < o.x
    def __repr__(self): return f"V({self.x!r}, {self.y})"
V = functools.total_ordering(V)
print(V(1) <= V(2), V(3) > V(2), sorted([V(2), V(1)]), f"{math.pi:.3f}|{42:>6}|{'x':^5}|{255:#x}|{1234567:,}|{0.5:.0%}")
def g(l: List[int]) -> Dict[str, int]:
    first, *rest = l
    return {"f": first, "n": len(rest)}
print(g([1, 2, 3]), (n := 5) + n, [i for i in range(5) if i % 2], {i: i * i for i in range(3)})
def gen():
    try:
        got = yield 1
        yield got
    finally:
        print("closed")
q = gen(); print(next(q), q.send("hi")); q.close()
try:
    try: 1 / 0
    except ZeroDivisionError as e: raise ValueError("bad") from e
except ValueError as e: print(repr(e), repr(e.__cause__))
import asyncio
async def work(n):
    await asyncio.sleep(0.01 * n); return n
async def main(): print(await asyncio.gather(work(2), work(1)))
asyncio.run(main())
class Bad:
    def __hash__(self): return 1
    def __eq__(self, o): return self is o
d = {}
for i in range(1000): d["k%d" % (i * 7919 % 1000)] = i
print(list(d)[:4], list(d.values())[-3:], len(d))
for i in range(0, 1000, 3): del d["k%d" % i]
d["k3"] = "back"; d[1.5] = 2; d[(1, 2)] = 3; d[None] = 4
print(len(d), list(d)[:3], list(d)[-4:], d.popitem(), d.popitem(), "k6" in d, d["k3"], d.pop("k1"))
bs = [Bad() for _ in range(50)]; e = {b: i for i, b in enumerate(bs)}
print([e[b] for b in bs] == list(range(50)), {1: "a", True: "b", 1.0: "c"}, {"z": 1} | {"a": 2, "z": 3})
s = dict(b=1, a=2); s.pop("b"); s["b"] = 3; print(s, dict(s) == {"b": 3, "a": 2}, s.copy(), list(reversed(list(s))))
x = {}
for i in range(5000): x[i] = i; x.pop(i - 10, None)
print(len(x), list(x)[0], sum(x))
def kw(**k): return list(k)
print(kw(z=1, y=2, x=3))
Q = namedtuple("Q", "a, b c", defaults=(8, 9))
print(Q(1), Q(1, 2), Q(1, c=3), Q._make("xyz"), Q._fields, Q(1) == (1, 8, 9), Q(4).b, Q(1)._asdict())
for bad in (lambda: Q(), lambda: Q(1, 2, 3, 4), lambda: Q(1, z=2), lambda: Q(1, a=2)):
    try: bad()
    except TypeError: print("TypeError", end=" ")
print()
q = deque()
for i in range(100): q.append(i); q.appendleft(-i)
for i in range(60): q.popleft(); q.pop()
q.rotate(3); q.extendleft([1, 2]); print(len(q), q[0], q[-1], list(q)[:6], 39 in q, 99 in q)
q = deque("abc", 3); q.append("d"); print(q, q.maxlen); q.appendleft("z"); print(q, list(reversed(q)))
o = OrderedDict(a=1, b=2, c=3); o.move_to_end("a"); o.move_to_end("c", last=False); print(list(o), o.popitem(last=False), o)
