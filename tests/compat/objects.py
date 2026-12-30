# __dict__, descriptors, modules as objects, copies.
import types, sys, functools
class A:
    c = 5
    def __init__(s): s.a = 1
a = A(); d = a.__dict__
d["b"] = 2; a.e = 3; print(sorted(d.items()), a.b, a.a, vars(a) is d, "e" in d)
d.update(x=1, a=7); print(a.x, a.a); del a.x; print("x" in d, hasattr(a, "x"))
del d["a"]; print(hasattr(a, "a")); d["".join(["z", "z"])] = 4; print(a.zz)
object.__setattr__(a, "q", 1); print(d["q"]); d.clear(); print(a.__dict__, hasattr(a, "b")); a.n = 1; print(d, a.c)
class Borg:
    s = {}
    def __init__(self): self.__dict__ = self.s
x, y = Borg(), Borg(); x.v = 1; print(y.v, Borg.s)
try: x.__dict__ = 5
except TypeError: print("TypeError")
class B(dict):
    pass
b = B(k=1); b.t = 2; b.__dict__["u"] = 3; print(b, b.u, b.__dict__)
for i in range(300): d["k%d" % i] = i
print(a.k299, len(d), all(getattr(a, "k%d" % i) == i for i in range(300)))
class LP:
    def __init__(s, f): s.f = f
    def __get__(s, o, c=None): return s.f(c or type(o))
class C:
    x = LP(lambda c: c.__name__)
class D(C): pass
print(C.x, D.x, D().x)
class E:
    @functools.cached_property
    def p(self): print("once"); return 1
e = E(); print(e.p, e.p, type(E.p).__name__, e.__dict__); del e.p; print(e.p)
m = types.ModuleType("mine", "doc"); m.v = 1; print(m.__name__, m.__doc__, m.v, "mine" in sys.modules, isinstance(m, types.ModuleType))
class M(types.ModuleType):
    def __getattr__(self, n): return n * 2
    z = 3
k = M("kk"); k.w = 1; print(k.w, k.zz, k.z, k.__name__, isinstance(k, types.ModuleType)); sys.modules["kk"] = k
import kk; from kk import ab, w; print(kk is k, ab, w)
class F:
    def find_spec(self, name, path, target=None):
        import importlib.util
        return importlib.util.spec_from_loader(name, self) if name.startswith("made") else None
    def create_module(self, spec): return None
    def exec_module(self, mod): mod.hi = mod.__name__.upper()
sys.meta_path.append(F())
import made_up; print(made_up.hi)
try: import nothing_here
except ImportError as e: print("ImportError")
import copy; q = A(); r = copy.copy(q); r.a = 9; print(q.a, r.a)

import copy, collections, array
class A:
    def __init__(s, l): s.l = l
q = A([1]); r = copy.copy(q); s = copy.deepcopy(q); r.z = 9
print(r.l is q.l, s.l is q.l, s.l, hasattr(q, "z"))
l = [1, [2]]; l.append(l); m = copy.deepcopy(l); print(m[2] is m, m[1] is l[1], m[:2])
class D(dict): pass
d = D(a=[1]); d.x = [5]; e = copy.deepcopy(d); print(e, type(e).__name__, e.x, e["a"] is d["a"], copy.copy(d)["a"] is d["a"])
class L(list): pass
print(copy.copy(L([1, 2])), type(copy.deepcopy(L([1]))).__name__)
class S:
    def __init__(s): s.a = 1
    def __getstate__(s): return {"b": 2}
    def __setstate__(s, st): s.st = st
print(copy.copy(S()).__dict__)
class R:
    def __init__(s, v): s.v = v
    def __reduce__(s): return R, (s.v + 1,)
print(copy.copy(R(1)).v, copy.deepcopy(R(1)).v)
class K:
    def __copy__(s): return "c"
    def __deepcopy__(s, m): return "d"
print(copy.copy(K()), copy.deepcopy([K()]))
P = collections.namedtuple("P", "a b")
print(copy.copy(P(1, [2])), copy.deepcopy(P(1, [2])), copy.copy(collections.OrderedDict(a=1)), copy.deepcopy(collections.deque([1, [2]])), copy.deepcopy(collections.defaultdict(list, {1: [2]})))
print(copy.copy(array.array("i", [1])), copy.deepcopy((1, [2])), copy.copy({1}), copy.deepcopy({"a": (1, 2)}), copy.copy(len) is len)
e = copy.copy(ValueError("x", 1)); print(e.args)
import datetime; x = datetime.date(2020, 1, 2); print(copy.deepcopy(x) == x)
