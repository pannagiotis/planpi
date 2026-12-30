from collections import deque, namedtuple, defaultdict
from dataclasses import dataclass
from enum import Enum
class Color(Enum):
    RED = 1
    BLUE = 2
@dataclass
class P:
    x: int
    y: int = 0
N = namedtuple("N", "a b")
def f(v):
    match v:
        case 0 | 1: return "small"
        case -1: return "minus one"
        case 2.5 | 3 + 4j: return "number"
        case "a" | "b" as s: return "letter " + s
        case None: return "none"
        case True: return "true"
        case Color.RED: return "red"
        case Color(): return "color"
        case P(0, 0): return "origin"
        case P(x=0, y=yy): return f"on y at {yy}"
        case P(x, 5 as five): return f"x {x} {five}"
        case P(): return "point"
        case []: return "empty"
        case [x]: return f"one {x}"
        case ["go", ("n" | "s") as d]: return "go " + d
        case ["go", *where]: return f"go {where}"
        case (a, [b, *_], *c, d) if a != d: return f"nested {a} {b} {c} {d}"
        case [_, _]: return "pair"
        case {"type": "t", "v": [first, *_], **rest}: return f"map {first} {rest}"
        case {"k": int(n) | float(n)}: return f"k {n}"
        case {"k": str() as s}: return f"text {s}"
        case {}: return "mapping"
        case int(n) if n > 100: return f"big {n}"
        case int() | float(): return "a number"
        case str(s): return "text " + s
        case bytes(): return "bytes"
        case _: return "other"
for v in (0, 1, 2, -1, 2.5, 3+4j, "a", "b", "c", None, True, False, Color.RED, Color.BLUE, P(0, 0), P(0, 3), P(7, 5), P(1, 1), [], (), [1], (1,), ["go", "n"], ["go", "x"],
          ["go", 1, 2], (1, [2, 3], 4, 5, 6), (1, [2], 1), [3, 4], {"type": "t", "v": [1, 2], "z": 3}, {"k": 1}, {"k": 1.5}, {"k": "s"}, {"k": []}, {}, 1000, 50, b"x", {1}, deque([1, 2]), N(1, 2), range(1), "", lambda: 0):
    print(f(v))
match = 5; case = 6
match += 1
print(match, case, [match, case])
def match(x): return x
print(match(3))
for i in range(5):
    match i:
        case 1: continue
        case 3: break
        case n:
            match n, n + 1:
                case 0, 1: print("first")
                case (a, b): print(a, b)
    print("after", i)
match (1, 2):
    case (x, y) if x > y: print("no")
    case x, y: print("yes", x, y)
match {"a": {"b": [1, {"c": 2}]}}:
    case {"a": {"b": [1, {"c": deep}]}}: print(deep)
try:
    match P(1): 
        case P(1, 2, 3): pass
except TypeError as e: print(e)
d = defaultdict(int)
match d:
    case {"q": _}: print("no")
    case _: print(len(d))
