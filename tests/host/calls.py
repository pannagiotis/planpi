# Calls every built-in function, type and method with random arguments.
# fuzz.py --calls puts a line "seed = ..." in front and runs it.
import sys, random, array, collections, io, struct, builtins, re, functools, operator, itertools, json, time, math, errno, select, asyncio
import _re, _mt, umath, ucollections, ustruct, ujson, uio, uos, usys, urandom, ubinascii, uhashlib, uheapq, uerrno, utime, uselect, planpi, _screen, _socket, _tls, _image, deflate

r = random.Random(seed)


class Evil:
    """Does something unexpected whenever it is asked for anything."""
    def _do(self, *a):
        k = r.randrange(9)
        x = r.choice(pool)
        try:
            if k == 0: x.clear()
            elif k == 1: x.append(self)
            elif k == 2: x.extend(b"abcdefghijklmnopqrstuvwxyz" * 9)
            elif k == 3: del x[:]
            elif k == 4: x.pop()
        except Exception:
            pass
        if k == 5: raise ValueError
        return r.choice((0, 1, -1, 3, 10**9, 2**70, None, "s", True, 1.5, self, [], b"x", NotImplemented))
    __len__ = __index__ = __int__ = __float__ = __hash__ = __bool__ = __eq__ = __lt__ = __gt__ = __iter__ = __next__ = _do
    __getitem__ = __setitem__ = __delitem__ = __contains__ = __call__ = __add__ = __radd__ = __mul__ = __iadd__ = __str__ = __repr__ = _do
    __enter__ = __exit__ = __get__ = __set__ = __format__ = __reversed__ = __missing__ = __round__ = __abs__ = __neg__ = __bytes__ = _do
    readinto = write = read = ioctl = close = send = throw = _do


class L(list): pass
class D(dict): pass
class Str(str): pass
class I(int): pass
class T(tuple): pass
class B(bytes): pass
class E(Exception): pass
class Short(list):
    def __len__(self): return 1
class Long(list):
    def __len__(self): return 1000


def gen():
    x = yield 1
    yield x


def fresh():
    return [
        0, 1, -1, 2, 3, 7, 255, 256, -129, 65536, 2**30 - 1, 2**30, -2**30 - 1, 2**31, 2**32, -2**63, 2**64, 10**40, True, False, None, ...,
        0.0, -0.0, 1.5, 1e308, float("inf"), float("nan"), 1j, NotImplemented,
        "", "a", "abc", "é", "\U0001F600x", "x" * 300, "%s %d", "{} {x!r:>{y}}", "a,b", "\0", "utf-8", "rb", "strict", "<I", "8s", "1000000000x", "P", "i",
        b"", b"a", b"\xff\xfe", b"abc" * 50, bytearray(), bytearray(b"hello"), bytearray(100), memoryview(b"abcdef"), memoryview(bytearray(10))[2:7],
        array.array("i", [1, 2, 3]), array.array("d", [1.5]), array.array("Q", range(9)), memoryview(array.array("H", range(5))),
        [], [1, 2, 3], [3, "a", None], ["a", "b"], list(range(50)), (), (1,), (1, 2), ("a", 1), ((1, 2), (3, 4)), {}, {"a": 1}, {1: 2, (1, 2): 3}, {1, 2}, frozenset("ab"),
        range(5), range(0), range(2**31 - 3, 2**31 + 3), range(5, -5, -2), slice(None), slice(1, 3), slice(None, None, -1), slice(-100, 10**12, 7), slice("a", 1),
        iter([1, 2]), iter({1: 2}), iter("abc"), gen(), gen, zip([1], [2]), map(str, [1]), enumerate("ab"), reversed([1, 2]), (x for x in "ab"),
        int, str, list, dict, object, type, bytearray, Exception, OSError, StopIteration, E, L, D, Evil, len, print.__class__, lambda *a, **k: a, lambda x: x, "".join,
        E(1), ValueError("x"), OSError(2, "x"), StopIteration(5), object(), Evil(), Evil(), Evil(),
        L([1, 2]), D(a=1), Str("sub"), I(5), T((1, 2)), B(b"zz"), Short([1, 2, 3]), Long([1, 2, 3]),
        io.StringIO("text\nmore"), io.BytesIO(b"bytes"), collections.deque([1, 2, 3], 5), ucollections.deque((1, 2), 4), ucollections.OrderedDict(a=1),
        collections.namedtuple("NT", "x y")(1, 2), property(len), staticmethod(len), classmethod(len), super(L, L()), dict.fromkeys("abc").keys(), {1: 2}.items(),
        uhashlib.sha256(b"x"), re.compile("(a)|b*"), sys, struct, struct.Struct("<HH") if hasattr(struct, "Struct") else 1, umath.sin, open("/tmpfile", "w+"),
    ]


pool = fresh()
SKIP = {"exit", "quit", "input", "sleep", "sleep_ms", "sleep_us", "key", "kill", "help", "_exit", "breakpoint", "print_exception", "wait", "spawn", "run",
        "exec", "execfile", "main", "ticks_cpu", "seed_all", "set_wakeup_fd", "print"}
targets = []
modules = [builtins, _re, _mt, umath, ucollections, ustruct, ujson, uio, uos, usys, urandom, ubinascii, uhashlib, uheapq, uerrno, utime, uselect, planpi, _screen, _socket, _tls, _image, deflate, array]
for m in modules:
    for name in dir(m):
        if name not in SKIP and not (m is usys and name in ("stdin", "stdout", "stderr", "path", "argv")):
            f = getattr(m, name)
            if callable(f):
                targets.append(f)
special = ["__iter__", "__len__", "__getitem__", "__setitem__", "__delitem__", "__contains__", "__add__", "__mul__", "__eq__", "__lt__", "__hash__", "__repr__", "__call__",
           "__next__", "__enter__", "__exit__", "__init__", "__new__", "__class__", "__dict__", "__name__", "__bases__", "__mro__", "__get__", "__setattr__", "__getattribute__"]
OPS = [lambda a, b: a + b, lambda a, b: a - b, lambda a, b: a * b if not (isinstance(a, int) and isinstance(b, int)) and not isinstance(b, int) or b < 1000 else 0,
       lambda a, b: a % b, lambda a, b: a // b, lambda a, b: a / b, lambda a, b: a & b, lambda a, b: a | b, lambda a, b: a ^ b, lambda a, b: a == b, lambda a, b: a < b,
       lambda a, b: a in b, lambda a, b: a[b], lambda a, b: a @ b, lambda a, b: a >> b, lambda a, b: divmod(a, b), lambda a, b: a[b:], lambda a, b: a[:b], lambda a, b: a[::b],
       lambda a, b: a.__setitem__(b, 1), lambda a, b: [*a, *b], lambda a, b: {**a, **b}, lambda a, b: format(a, b), lambda a, b: isinstance(a, b), lambda a, b: b % a,
       lambda a, b: a << (b if isinstance(b, int) and b < 5000 else 3), lambda a, b: -a, lambda a, b: ~a, lambda a, b: f"{a}{b!r}", lambda a, b: hash(a)]


def assign(a, b, c): a[b] = c
def delete(a, b): del a[b]
def inplace(a, b): a += b
def times(a, b): a *= b if not isinstance(b, int) or b < 1000 else 2
def unpack(a): x, *y, z = a
def loop(a):
    for i, x in enumerate(a):
        if i > 100: break


PATTERNS = [r"(a|b)*?c{2,5}(?=x)", r"(?i)(?P<n>\w+)\s+(?P=n)\b", r"^(?:[^a-z]|\d)+$", r"(?<=ab)c|(?<!x)(y)(?(1)z|w)", r"((a*)*b)+", r"[\u0370-\u03ff]+.\Z"]
CODES = [list(re.compile(p, re.M if i % 2 else 0)._code) for i, p in enumerate(PATTERNS)]
TEXTS = ["abcabc cc x yz aa aa", "Ab ab \u03b1\u03b2 9 9", "", "a" * 40, b"abc \xff\xfe yz", "x\ny\n"]


def edge():
    return r.choice((0, 1, 2, 3, 5, 12, -1, -2, 99999, 100000, 2**31 - 1, -2**31, 2**30, 2**20, 128, 65, r.randrange(-300, 300)))


def regex():
    """The matcher, with a damaged pattern program."""
    code = CODES[r.randrange(len(CODES))][:]
    for _ in range(r.randrange(4)):
        i = r.randrange(len(code))
        k = r.randrange(5)
        if k == 0: del code[i]
        elif k == 1: code.insert(i, edge())
        elif k == 2: code[i] = edge()
        elif k == 3: code[i] = r.randrange(30)
        else: code = code[:i + 1]
    s = r.choice(TEXTS)
    regs = _re.run(array.array("i", code), s, r.choice((0, 0, 0, edge())), r.choice((-1, -1, edge())), r.random() < .5, r.random() < .3, r.random() < .3)
    if regs:
        for x in regs[:4]:
            _re.chars(s, x)
        _re.cut(s, regs[0], regs[1])


def generator():
    """The random numbers, with a damaged state."""
    state = array.array("I", [r.getrandbits(32) for _ in range(625)])
    state[624] = r.choice((0, 1, 623, 624, 625, 2**31, 2**32 - 1, 2**30 + 1))
    s = memoryview(bytearray(bytes(state)))
    for _ in range(3):
        _mt.random(s), _mt.bits(s, r.choice((1, 31, 32, 33, 700))), _mt.below(s, r.choice((1, 2, 1000, 2**31 - 1)))


for step in range(1500):
    if step % 50 == 0:
        pool = fresh()
    a, b, c = r.choice(pool), r.choice(pool), r.choice(pool)
    kind = r.randrange(12)
    try:
        if kind < 3:
            f = r.choice(targets)
            x = f(*[r.choice(pool) for _ in range(r.choice((0, 1, 1, 1, 2, 2, 3, 4, 7)))])
        elif kind < 7:
            names = [n for n in dir(a) + special if n not in SKIP]
            f = getattr(a, r.choice(names))
            if not callable(f):
                continue
            kw = {r.choice(("key", "end", "sep", "default", "x", "maxsplit", "reverse")): b} if r.random() < .1 else {}
            x = f(*[r.choice(pool) for _ in range(r.choice((0, 1, 1, 2, 2, 3, 4)))], **kw)
        elif kind == 7:
            x = r.choice(OPS)(a, b)
        elif kind == 10:
            x = regex()
        elif kind == 11:
            x = generator() if r.random() < .1 else regex()
        elif kind == 8:
            x = r.choice((lambda: assign(a, b, c), lambda: delete(a, b), lambda: inplace(a, b), lambda: times(a, b), lambda: unpack(a), lambda: loop(a), lambda: setattr(a, "x", b)))()
        else:
            x = type(a)(b) if r.random() < .5 else r.choice((str, repr, list, bytes, sorted, tuple, dict, set, bytearray))(a)
        if r.random() < .3:
            loop(x)
        if r.random() < .5:
            pool[r.randrange(len(pool))] = x
        elif r.random() < .3:
            repr(x)[:50]
    except MemoryError:
        pool = fresh()
    except (Exception, SystemExit, KeyboardInterrupt, GeneratorExit):
        pass
