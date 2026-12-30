# inspect.signature() and friends
import inspect, functools


def show(f):
    try:
        s = inspect.signature(f)
        print(s, [(p.name, int(p.kind), p.default is p.empty) for p in s.parameters.values()])
    except (TypeError, ValueError) as e:
        print(type(e).__name__)


def plain(): pass
def some(a, b=1, *args, c, d="x", **kwargs): pass
def only(a, *, k=None, m): pass
def gen(x, y=(1, 2)): yield x
def outer(q):
    def inner(z, w=q, *, v): return q, z
    return inner


class A:
    def __init__(self, n, m=2): pass
    def meth(self, x, y=None): pass
    def __call__(self, only_this): pass
    @staticmethod
    def st(a, b): pass
    @classmethod
    def cl(cls, a, b=3): pass


def deco(f):
    @functools.wraps(f)
    def g(*args, **kwargs): return f(*args, **kwargs)
    return g


@deco
def wrapped(a, b=5): pass


for f in (plain, some, only, gen, outer, outer(3), lambda p, *args: p, A, A.meth, A(1).meth, A(1), A.st, A.cl, wrapped, 5):
    show(f)
print(inspect.isfunction(plain), inspect.isfunction(outer(1)), inspect.isfunction(gen), inspect.isfunction(len), inspect.isfunction(A))
print(inspect.isclass(A), inspect.isclass(A(1)), inspect.ismethod(A(1).meth), inspect.isgeneratorfunction(gen), inspect.isgenerator(gen(1)), inspect.ismodule(inspect))
print(inspect.getmro(A) == (A, object), [n for n, v in inspect.getmembers(A(1), inspect.ismethod) if not n.startswith("__")])
