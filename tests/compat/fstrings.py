import time, sys
x = 5; name = "bob"; d = {"a": 1, "b:c": 2}; w = 10; pi = 3.14159; items = [1, 2, 3]
tests = r'''
f"{time.strftime('%H:%M', (2020,1,2,3,4,5,0,0,0))}"
f"{'}'}{'{'}{':'}{'!'}"
f"{d['b:c']}"
f"{x:>{w}}|{pi:{w}.{x-3}f}|{pi:{w}.{2}}"
f"{x!r:>5}{name!r}{name!s}{'é'!a}"
f"{name!r }{ name }{ name !r}"
f"{x=} {x = } {name=} {name=!s} {pi=:.2f} {x+1=}"
f"{(lambda a: a * 2)(4)}"
f"{ {1: 2}[1] } { {'a', 'a'} }"
f"{{}} {{{x}}} {{x}} }}"
f"{x if x != 3 else 4} {x!=3} {x==5}"
f"{f'{x}'}"
f"{f'{x:{w}}' + f'{name!r}'}"
f"{f"{f"{x}"}"}"
f"{", ".join(str(i) for i in items)}"
f"{'\n'.join(['a', 'b'])}"
f"a\n\t\x41\u00e9\\{x}\\"
f"\x7b{x}\x7d"
rf"\d{x}\n"
fr"\{x}"
"{" f"{x}" "}" "{}"
f"{x}" f"{name}" 'z'
"%s{}" f"{x}" % 3
f"{x}" "%d" % 4
f""" {
 x
 + 1 } "{name}" '{x}' """
f"{name.upper():*^9}"
f"{items[1:]} {items[::-1]!r:>12}"
f"{1,2} {1,}"
f"{sum([i for i in items if i > 1]):05d}"
f"{x:,} {1234567:,} {0.5:%} {255:#x} {255:08b}"
f"{x:{'>' + str(w)}}"
f"{x:{'0>3'}} {name:{'*'}^{w}}"
f"{"it's"}"
f"{x:}{x!r:}"
f"{ '\\' }{'a\'b'}"
f"" f"{''}"
f"{x}".zfill(3)
f"{x}{x}"[0]
len(f"{x}")
[f"{i}:{j}" for i, j in d.items()]
{f"{x}": f"{name}"}
f"{'a' 'b'}{f'c' 'd'}"
f"{time.strftime('%Y', (2020,1,2,3,4,5,0,0,0)):>{len('abcdef')}}"
f"{x:{x}{x}}"
f"{d.get('zz', '}')}"
f"é{name}ü"
f"{'ü'}"
F"{x}" + Rf"{x}\q"
f"{*items,}"
f"{(y := 3)} {y}"
f"{x >> 1 << 2 >= 3}"
f"{x:%d}" if 0 else 1
f"{x"
f"{}"
f"{x!z}"
f"}"
f"{x:{y"
f"{1 +}"
f"{x!}"
f"{!r}"
'''
import re
parts = [p for p in re.split(r'\n(?=[^ ])', tests) if p.strip()]
for t in parts:
    try:
        print(t, "=>", repr(eval(t)))
    except SyntaxError:
        print(t, "=> SyntaxError")
    except Exception as e:
        print(t, "=>", type(e).__name__, e)
class Fmt:
    def __format__(self, spec): return f"<{spec}>"
    def __repr__(self): return "R{}"
print(f"{Fmt()} {Fmt():{{}}} {Fmt():a{x}b{name}c} {Fmt()!r}" if 0 else f"{Fmt()} {Fmt():a{x}b{name}c} {Fmt()!r}")
print(f'''{Fmt():%Y-%m "q" 'z' [1]}
{x:
}''' if 0 else f'''{Fmt():%Y-%m "q" 'z' [1]}''')
print(f"{x}"
      f" and {name}"
      " {plain}"); print("next")
def g():
    yield f"{(yield 1)}"
print(list(g()))
