# The modules that libraries from PyPI need. Each part is on its own, so that one failure does not hide the others.
parts = []
def part(f):
    parts.append(f)
    return f

@part
def decimals():
    from decimal import Decimal as D, getcontext, localcontext, ROUND_HALF_UP, InvalidOperation
    print(D("1.1") + D("2.2"), D(1) / D(7), D("1e3").normalize(), D("2.675").quantize(D("0.01"), ROUND_HALF_UP), D(2).sqrt(), D("NaN").is_nan(), D("-0.5") < 0, max(D(1), D(2)))
    with localcontext() as c:
        c.prec = 5
        print(D(1) / D(3), D(10) ** 20)
    print({D(1): 1}[1], hash(D("1.50")) == hash(D("1.5")), f"{D('1234567.891'):,.2f}", D("3.7") // 1, D(7) % 3, int(D("9.9")), float(D("0.1")), D(0.1), repr(D("5.0")), D(1) == 1.0)
    try: D("x")
    except InvalidOperation as e: print("InvalidOperation")

@part
def abcs():
    from collections.abc import Mapping, MutableMapping, Sequence, MutableSequence, Set, Iterable, Iterator, Callable, Hashable, Sized, Generator, Container
    import numbers, collections
    things = [1, "a", b"", [], (), {}, set(), frozenset(), iter([]), (i for i in ""), len, lambda: 1, range(3), 1.5, None, collections.deque(), collections.OrderedDict(), collections.Counter(), int, object()]
    for a in (Mapping, MutableMapping, Sequence, MutableSequence, Set, Iterable, Iterator, Callable, Sized, Generator, Container):
        print(a.__name__, [isinstance(t, a) for t in things])
    print([isinstance(t, Hashable) for t in things if not callable(t)])
    for a in numbers.Number, numbers.Integral, numbers.Real, numbers.Complex:
        print(a.__name__, [isinstance(v, a) for v in (1, 1.5, True, 1j, "1")])
    class M(MutableMapping):
        def __init__(self): self.d = {}
        def __getitem__(self, k): return self.d[k]
        def __setitem__(self, k, v): self.d[k] = v
        def __delitem__(self, k): del self.d[k]
        def __iter__(self): return iter(self.d)
        def __len__(self): return len(self.d)
    m = M(); m.update({"a": 1}, b=2); m.setdefault("c", 3)
    print(m.pop("a"), m.get("x", 9), list(m.items()), "b" in m, m == {"b": 2, "c": 3}, len(m), dict(m), isinstance(m, Mapping), m.pop("zz", None), sorted(m.keys() | {"q"}), 3 in m.values())
    class S(Sequence):
        def __getitem__(self, i): return [3, 1, 3][i]
        def __len__(self): return 3
    print(list(S()), S().count(3), S().index(1), list(reversed(S())), 1 in S(), issubclass(S, Sequence), issubclass(S, Mapping))
    try: Mapping()
    except TypeError: print("TypeError")
    from abc import ABC, ABCMeta
    class A(ABC): pass
    class B(A): pass
    class C: pass
    B.register(C)
    print(isinstance(C(), A), isinstance(C(), B), issubclass(int, A), issubclass(C, (int, B)))

@part
def bases():
    class A(dict): pass
    class B(dict): pass
    class C(A, B): pass
    print(C(a=1), isinstance(C(), B))
    class E(ValueError, KeyError): pass
    for k in ValueError, KeyError, LookupError:
        try: raise E("x")
        except k as e: print(type(e).__name__, e.args)
    try:
        class X(int, str): pass
    except TypeError: print("TypeError")
    def f(*a, **k): return a, k
    print(f(1, x=2, *[3, 4], y=5, *(6,), **{"z": 7}))

@part
def characters():
    import unicodedata as u
    for c in "aÀ1²½ 中ａأ\u0301\n€٣":
        print(hex(ord(c)), u.category(c), u.bidirectional(c), u.east_asian_width(c), u.combining(c), u.mirrored(c), u.decomposition(c), u.numeric(c, None), u.digit(c, None), u.decimal(c, None))
    for s in "Ἀθῆναι", "e\u0301\u0323", "한국어", "ﬁ①Å", "\u1100\u1161\u11a8", "a\u0315\u0300\u05ae\u0301b", "\u0958", "ệ":
        print([ascii(u.normalize(f, s)) for f in ("NFC", "NFD", "NFKC", "NFKD")])
    print(u.is_normalized("NFC", "é"), "".join(c for c in u.normalize("NFD", "άέή") if not u.combining(c)))

@part
def literals():
    import ast
    for s in "1", "-1.5e3", "[1, 'a', (2,), {3: None, 'x': [True]}]", "{1}", "()", "(1)", "1, 2", "b'a\\x00'", "'a' \"b\"", "1+2j", "0x1F", "'''q\n'''", "set()", "{}", " [ ] ", "[1,]", "1_000":
        print(ast.literal_eval(s))
    for s in "open('x')", "a", "1+1", "[1", "1 2", "f'{1}'", "", "[,]", "().__class__", "{1:2, 3}", "True.x", "1if 1else 2":
        try: print("BAD", s, ast.literal_eval(s))
        except (ValueError, SyntaxError): print("refused")

@part
def codec():
    import codecs, io
    print(codecs.decode(b"\xef\xbb\xbfa", "utf-8-sig"), codecs.encode("é", "latin-1"), codecs.encode("Hello, World", "rot13"), codecs.lookup("UTF8").name, codecs.lookup("latin1").name)
    d = codecs.getincrementaldecoder("utf-8")()
    print([d.decode(bytes([b])) for b in "aé€😀".encode()], codecs.getreader("utf-8")(io.BytesIO("é\nb".encode())).readlines())
    b = io.BytesIO(); codecs.getwriter("utf-8")(b).write("ü"); print(b.getvalue())
    try: codecs.lookup("nonsense")
    except LookupError as e: print(e)

@part
def logs():
    import logging, io, warnings
    f = io.StringIO()
    h = logging.StreamHandler(f); h.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    a, b = logging.getLogger("a.b.c"), logging.getLogger("a")
    b.addHandler(h); b.setLevel(logging.INFO); b.propagate = False
    a.info("one %d", 1); a.debug("no"); a.warning("two %(x)s", {"x": 2}); logging.getLogger("a.b").error("three")
    try: 1 / 0
    except ZeroDivisionError: a.exception("four")
    print(f.getvalue().split("Traceback")[0], "ZeroDivisionError" in f.getvalue(), a.parent.name, a.getEffectiveLevel(), a.isEnabledFor(10), logging.getLevelName(20), logging.getLevelName("ERROR"))
    logging.getLogger("lib").addHandler(logging.NullHandler())
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        warnings.warn("old", DeprecationWarning); warnings.warn("x")
    print([(str(i.message), i.category.__name__) for i in w])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        try: warnings.warn("bad")
        except UserWarning as e: print("raised", e)

@part
def others():
    import importlib, threading, queue, uuid, ipaddress, configparser, tomllib, calendar, shlex, difflib, gettext, contextvars, copyreg, reprlib, graphlib, sys, string, optparse, mimetypes, sched, time
    print(importlib.import_module("os.path") is __import__("os").path, importlib.import_module(".parse", "urllib").__name__)
    with threading.Lock() as l: print(l)
    r = threading.RLock(); r.acquire(); print(r.acquire(), threading.current_thread().name)
    q = queue.PriorityQueue(); q.put(2); q.put(1); print(q.get(), q.qsize())
    try: q.get(); q.get_nowait()
    except queue.Empty: print("Empty")
    print(uuid.uuid5(uuid.NAMESPACE_DNS, "python.org"), len(str(uuid.uuid4())), uuid.UUID(int=5), uuid.uuid4().version)
    print(ipaddress.ip_address("10.0.0.1") in ipaddress.ip_network("10.0.0.0/8"), ipaddress.ip_address("::1").is_loopback, ipaddress.ip_network("192.168.1.0/30").num_addresses)
    c = configparser.ConfigParser(); c.read_string("[a]\nx = 1\ny = %(x)s2\n[b]\nz: yes"); print(c["a"]["y"], c.getboolean("b", "z"), c.sections())
    print(tomllib.loads("a = 1\n[b]\nc = [1.5, 'x', true]\nd = 2020-01-02"))
    print(calendar.month(2024, 2), calendar.monthrange(2023, 2)[1], calendar.isleap(2000), calendar.MONDAY == 0)
    print(shlex.split("a 'b c' \"d\\\"e\" f\\ g"), shlex.quote("it's"), list(difflib.unified_diff(["a\n", "b\n"], ["a\n", "c\n"])), difflib.get_close_matches("appel", ["ape", "apple", "peach"]))
    print(gettext.gettext("x"), gettext.ngettext("a", "b", 2), reprlib.repr(list(range(100))), list(graphlib.TopologicalSorter({"a": {"b"}, "b": {"c"}}).static_order()))
    v = contextvars.ContextVar("v", default=1); t = v.set(2); print(v.get(), contextvars.copy_context().run(lambda: (v.set(3), v.get())[1]), v.get()); v.reset(t); print(v.get())
    p = optparse.OptionParser(); p.add_option("-n", type="int", dest="n"); print(p.parse_args(["-n", "3", "x"])[0].n, mimetypes.guess_type("a.html"))
    s = sched.scheduler(time.time, time.sleep); s.enter(0, 1, print, ("ran",)); s.run()
    print(sys.version_info >= (3, 8), sys.version_info[:1], sys.version_info.major)

for f in parts:
    try: f()
    except Exception as e:
        import sys
        print("FAILED", f.__name__, type(e).__name__, e)
        if hasattr(sys, "print_exception"): sys.print_exception(e)
