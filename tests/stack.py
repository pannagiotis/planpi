# Runs in Plan Π: large things that must not go on the stack, also when memory is short.
import sys


class A:
    def m(self, *a): return len(a)
    def __getattr__(self, n): raise AttributeError


def attempt(f):
    try:
        return f()
    except (MemoryError, ImportError, ValueError, RuntimeError, KeyError, SyntaxError) as e:
        return type(e).__name__


a = A()
items = [0] * 400000
hog = []
print(a.m(*items))
src = "def f():\n" + "".join(" v%d=%d\n" % (i, i) for i in range(4000)) + " return v3999\n"
g = {}
exec(src, g)
del src
f = g["f"]
print(f())
name = "p" * 300000
for size in (1 << 20, 1 << 17, 1 << 14, 1 << 11):
    try:
        while True: hog.append(bytearray(size))
    except MemoryError:
        pass
    r = [attempt(lambda: a.m(*items)), attempt(f), attempt(lambda: exec("from . import x", {"__name__": name, "__path__": name})), attempt(lambda: __import__(name))]
    if len(hog) > 8: del hog[-3:]
hog.clear()     # not just "hog = None": an old reference may linger on the stack
print("STACK ok", a.m(1, 2), f())
