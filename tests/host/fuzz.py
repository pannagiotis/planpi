"""Runs Python programs, whole and damaged, in the memory-checked build of Plan Π's Python.

fuzz.py            all test programs as they are
fuzz.py N [SEED]   N damaged ones
fuzz.py --calls N [SEED]   random calls of everything built in; see calls.py
Programs that make the checker complain are kept in build/host/found/."""
import concurrent.futures, glob, os, random, re, subprocess, sys, warnings

TOP = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(TOP)
MP = "third_party/micropython/tests"
CORPUS = sorted(p for d in ("basics", "float", "micropython", "extmod", "misc", "import", "unicode", "stress", "io")
                for p in glob.glob(f"{MP}/{d}/*.py")) + sorted(glob.glob("tests/compat/*.py"))
BAD = re.compile(rb"ERROR: AddressSanitizer|runtime error:|: Assertion .* failed|internal error in the|DEADLYSIGNAL")
FOUND = "build/host/found"
os.makedirs(FOUND, exist_ok=True)


def run(path):
    try:
        p = subprocess.run(["build/host/python", path], stdin=subprocess.DEVNULL, capture_output=True, timeout=8)
        out = p.stdout[-20000:] + p.stderr[-20000:]
        if BAD.search(out) or p.returncode < 0:
            return out
    except subprocess.TimeoutExpired:
        pass


def run_text(text, seed):
    path = f"build/host/fuzz-{os.getpid()}-{seed}.py"
    with open(path, "wb") as f:
        f.write(text)
    out = run(path)
    os.remove(path)
    return out


def signature(out):
    """The kind of problem and where, to group reports."""
    kind = BAD.search(out)
    line = out[out.rfind(b"\n", 0, kind.start()) + 1:].split(b"\n")[0] if kind else b"signal"
    frames = re.findall(rb"#\d+ 0x\w+ in (\w+) \S*(?:py|python|extmod|shared|lib)/([\w./]+:\d+)", out)
    kind = re.sub(rb"==\d+==|0x\w+|address.*", b"", line)
    return (kind[:150] + b" | " + b" < ".join(a + b" " + b for a, b in frames[:4])).decode("latin1")


TOKEN = re.compile(rb"\w+|\s+|[^\w\s]")
VALUES = b"0 1 -1 2 255 256 -2**31 2**31 2**63 -2**64 1<<70 1e308 -0.0 float('nan') None True '' 'x' b'' b'\\xff' [] () {} set() [[]] " \
         b"object() type int str lambda*a,**k:a range(10) range(10**9) slice(None,None,-1) bytearray(3) memoryview(b'ab') Ellipsis " \
         b"'\\ud800' '\\U0010ffff' (1,2,3) iter([]) print open __name__ ()".split()
NAMES = [b"len", b"int", b"str", b"list", b"dict", b"__init__", b"__del__", b"__eq__", b"__hash__", b"__iter__", b"__next__", b"__index__",
         b"__getattr__", b"__len__", b"__class__", b"__dict__", b"__new__", b"__call__", b"self", b"super", b"yield", b"await", b"return"]


def damage(r, text, other):
    t = TOKEN.findall(text)
    for _ in range(r.choice((1, 1, 2, 3, 5, 10))):
        if not t:
            break
        i, kind = r.randrange(len(t)), r.randrange(9)
        if kind == 0:
            del t[i:i + r.randrange(1, 4)]
        elif kind == 1:
            t[i:i] = t[(j := r.randrange(len(t))):j + r.randrange(1, 12)]
        elif kind == 2:
            t[i] = r.choice(VALUES)
        elif kind == 3:
            numbers = [k for k, x in enumerate(t) if x.isdigit()]
            if numbers:
                t[r.choice(numbers)] = r.choice(VALUES)
        elif kind == 4:
            j = r.randrange(len(t))
            t[i], t[j] = t[j], t[i]
        elif kind == 5:
            words = [k for k, x in enumerate(t) if x[:1].isalpha()]
            if len(words) > 1:
                t[r.choice(words)] = r.choice(NAMES) if r.random() < .5 else t[r.choice(words)]
        elif kind == 6:
            o = TOKEN.findall(other)
            j = r.randrange(len(o) + 1)
            t[i:i] = o[j:j + r.randrange(1, 40)]
        elif kind == 7:
            b = bytearray(t[i])
            b[r.randrange(len(b))] = r.randrange(256)
            t[i] = bytes(b)
        else:                                   # a statement moved elsewhere
            lines = b"".join(t).split(b"\n")
            lines.insert(r.randrange(len(lines)), lines.pop(r.randrange(len(lines))))
            t = TOKEN.findall(b"\n".join(lines))
    return b"".join(t)


def one(job):
    seed, path = job
    if path == "calls":
        text = b"seed = %d\n" % seed + open("tests/host/calls.py", "rb").read()
        return run_text(text, seed), f"calls {seed}", text
    if seed is None:
        return run(path), path, open(path, "rb").read()
    r = random.Random(seed)
    for _ in range(1 if r.random() < .1 else 50):     # mostly programs that still compile
        text = damage(r, open(r.choice(CORPUS), "rb").read(), open(r.choice(CORPUS), "rb").read())
        try:
            compile(text, "x", "exec")
            break
        except (SyntaxError, ValueError, OverflowError, MemoryError, RecursionError):
            pass
    return run_text(text, seed), f"seed {seed}", text


if __name__ == "__main__":
    warnings.simplefilter("ignore")
    calls = sys.argv[1:2] == ["--calls"] and sys.argv.pop(1)
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    first = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    jobs = [(s, calls and 'calls') for s in range(first, first + count)] or [(None, p) for p in CORPUS]
    seen = {}
    with concurrent.futures.ProcessPoolExecutor() as pool:
        for out, name, text in pool.map(one, jobs, chunksize=4):
            if out is None:
                continue
            s = signature(out)
            seen.setdefault(s, []).append(name)
            if len(seen[s]) == 1:
                n = len(seen)
                open(f"{FOUND}/{n}.py", "wb").write(text)
                open(f"{FOUND}/{n}.txt", "wb").write(out)
                print(f"[{n}] {name}: {s}", flush=True)
    print(f"{len(jobs)} programs, {sum(map(len, seen.values()))} reports of {len(seen)} kinds")
    sys.exit(bool(seen))
