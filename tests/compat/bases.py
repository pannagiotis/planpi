# Classes derived from list, dict and the like before their __init__ ran; __getattribute__, function.__get__, punycode.
class D(dict):
    def __init__(self, *a, **k):
        print(bool(self), len(self), self)
        self["x"] = 0
        dict.update(self, *a, **k)
print(sorted(D(b=1).items()))
class L(list):
    def __init__(self, *a):
        self.append(1)
print(L([5, 6]), L())
class S(set):
    def __init__(self, x):
        self.add(x)
print(sorted(S(3)))
class E(list):
    def __init__(self, a):
        super().__init__(a)
        self.n = len(self)
print(E("ab"), E("ab").n)
class A:
    c = 1
    def __init__(self): self.b = 2
    def f(self): return "f"
    def __getattr__(self, name): return "asked " + name
    @property
    def p(self): return "p"
a = A()
print(a.zz, object.__getattribute__(a, "b"), object.__getattribute__(a, "c"), object.__getattribute__(a, "f")(), object.__getattribute__(a, "p"))
try: object.__getattribute__(a, "zz")
except AttributeError as e: print(e)
def g(self, x=1): return self, x
def outer(n):
    def inner(self): return self, n
    return inner
print(g.__get__(5)(), g.__get__(5, int)(7), g.__get__(None, int) is g, outer(3).__get__("s")(), hasattr(g, "__get__"), hasattr(len, "__get__"))
class M:
    f = g
    h = outer(9)
    @property
    def q(self): return 1
m = M(); print(m.f(3)[1], m.h()[1], M.f is g)
class T:
    s = staticmethod(g)
    @property
    def q(self): return 1
print(T().s(4), T.s(4))
for s in "bücher", "ελλάδα", "日本語", "a-ü-b", "abc", "ü", "👍x", "":
    p = s.encode("punycode"); print(p, p.decode("punycode") == s)
for b in b"\xff", b"a-!":
    try: print(b.decode("punycode"))
    except UnicodeError: print("UnicodeError")
for f in lambda: "x".encode("nothing"), lambda: b"x".decode("nothing"):
    try: f()
    except LookupError as e: print(e)
import pkgutil
print(pkgutil.resolve_name("os.path:join") is __import__("os").path.join)
class L2(list): pass
class S2(set): pass
x = L2([1]); y = x; x += [2]; print(type(x).__name__, x is y, x)
x = S2([1]); y = x; x |= {2}; print(type(x).__name__, x is y, sorted(x))
print(A.__setattr__ is object.__setattr__, M.__delattr__ is object.__delattr__)
from collections import UserDict, UserList
import re, os, datetime
class U(UserDict):
    def __setitem__(self, k, v): super().__setitem__(k.lower(), v)
u = U(A=1, B=2); u.update({"C": 3}); v = u.copy(); v["D"] = 4
print(u, v, u.get("x", 5), u.pop("a"), len(u), "c" in u, u == {"b": 2, "c": 3}, sorted(u.items()), u.setdefault("Z", 9), type(v).__name__)
print(UserList([3, 1]) + [2], re.Scanner([("[0-9]+", lambda s, t: int(t)), ("[a-z]+", lambda s, t: t), (" +", None)]).scan("12 ab 3 !x"), os.SEEK_END, datetime.datetime(1970, 1, 2) - datetime.datetime(1970, 1, 1))
class N:
    def __new__(cls, *a): return object.__new__(cls)
    def like(self): return self.__new__(N)
print(type(N().like()).__name__, type(A().__new__(A)).__name__)
from typing import Protocol, runtime_checkable
@runtime_checkable
class Loud(Protocol):
    def shout(self): ...
    def whisper(self): ...
class Dog:
    def shout(self): pass
    whisper = shout
class Mouse:
    def whisper(self): pass
class Lion(Loud): pass
print(isinstance(Dog(), Loud), isinstance(Mouse(), Loud), isinstance(Lion(), Loud), isinstance(5, Loud), issubclass(Dog, Loud), isinstance(Dog(), Lion))
