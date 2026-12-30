# Must print the same in CPython and in Plan Π.
import json
x = {"a": [1, -2.5, 1e100, None, True, False, "q\"\\/\n\t\x01\b\f"], "é": {"β": "😀"}, "t": (1, 2), "e": [], "f": {}, 1: 2, None: 3, True: 4, 2.5: 5}
s = json.dumps(x); print(s); print(json.loads(s)); print(json.dumps(x, ensure_ascii=False, separators=(",", ":")))
print(json.dumps({"b": 1, "a": [1, {"c": []}]}, indent=2, sort_keys=True)); print(json.dumps([float("inf"), -float("inf"), float("nan")]))
print(json.loads(' [1, 2.0, -3e2, "\\ud83d\\ude00\\u00e9", {}, [], NaN, 12345678901234567890] '), json.loads(b'"x"'))
for bad in ["", "[1,", "[1 2]", '{"a" 1}', '{"a": 1,}', "{1: 2}", "[1,]", '"abc', '"\\q"', "nul", "01", "1 2", '"\n"', '"\\u12"', "[1}", "-", '{"a": 1 "b"}']:
    try: print(json.loads(bad))
    except json.JSONDecodeError as e: print(e.pos, e.lineno, e.colno, end="; ")
print()
class P: pass
for f in (lambda: json.dumps(P()), lambda: json.dumps({(1, 2): 3})):
    try: f()
    except TypeError as e: print(e)
l = []; l.append(l)
try: json.dumps(l)
except ValueError as e: print(e)
print(json.dumps(P(), default=lambda o: {"p": 1}), json.loads('{"a": 1, "b": 2}', object_pairs_hook=list), json.loads("[1.5]", parse_float=str))
