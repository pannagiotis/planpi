"""Runs MicroPython's test suite inside Plan Π.

Expected output comes from the test's .exp file or else from running the test
with this machine's CPython, which is how MicroPython itself is tested.
With --user each test has limits, which allow every file: the kernel then checks each step.
Usage: python_suite.py [-v] [--user] [substring of test name...]
"""
import glob, os, re, shutil, subprocess, sys, tempfile
sys.argv, args = sys.argv[:1], sys.argv[1:]
from smoke import VM

COMPAT = "tests/compat"             # our own, for /lib and files
SUITE = "third_party/micropython/tests"
FOLDERS = ["basics", "float", "extmod", "import", "io", "micropython", "misc", "stress", "unicode"]
VERBOSE = "-v" in args
USER = "--user" in args
ONLY = [a for a in args if a not in ("-v", "--user")]

# Tests that fail because Plan Π differs from MicroPython on purpose, or lacks what they need.
CPYTHON = "expects MicroPython's behaviour; Plan Π does what CPython does"
OWN_LIB = "Plan Π has its own module, written to follow CPython"
ABSENT = "Plan Π leaves this out"
CLIENT = "ssl has only the client side"
EXPECTED = {
    "basics/array_int_repr.py": "numbers of type l and L have 4 bytes here",
    "basics/array_limits_intbig.py": CPYTHON, "basics/array_micropython.py": CPYTHON, "basics/deque_micropython.py": CPYTHON,
    "basics/errno1.py": CPYTHON, "basics/fun_callstar_kwarg.py": CPYTHON, "basics/module2.py": CPYTHON, "basics/exception_chain.py": CPYTHON, "basics/ordereddict_eq.py": CPYTHON, "basics/python34.py": CPYTHON,
    "basics/slice_op.py": "slices can be hashed, as in CPython since 3.12",
    "basics/string_tstring_errors1.py": "a message printed only by MicroPython's own test version",
    "basics/struct_micropython.py": ABSENT + ": type codes that read any memory",
    "basics/builtin_help.py": "another help text", "basics/class_super.py": "a super object is printed differently",
    "basics/sys_stdio_buffer.py": "expects MicroPython's name for the class",
    "basics/weakref_callback_exception.py": "the .exp file has a pattern in it",
    "extmod/asyncio_gather.py": CPYTHON, "extmod/asyncio_gather_notimpl.py": CPYTHON, "extmod/deflate_stream_error.py": CPYTHON,
    "extmod/hashlib_final.py": CPYTHON, "extmod/json_dumps_extra.py": OWN_LIB, "extmod/re_limit.py": OWN_LIB, "extmod/re_split_empty.py": OWN_LIB,
    "extmod/re_split_notimpl.py": OWN_LIB, "extmod/re_stack_overflow.py": OWN_LIB, "extmod/platform_basic.py": ABSENT + ": platform.python_compiler",
    "extmod/select_poll_eintr.py": ABSENT + ": threads",
    "extmod/select_poll_custom.py": "classes are printed as in CPython", "extmod/ssl_basic.py": CLIENT, "extmod/ssl_ioctl.py": CLIENT,
    "extmod/ssl_keycert.py": CLIENT, "extmod/ssl_poll.py": CLIENT, "extmod/ssl_sslcontext.py": CLIENT, "extmod/ssl_sslcontext_verify_mode.py": CLIENT,
    "io/file_stdio2.py": "sys.stderr goes to the same console",
    "import/import_file.py": "another folder", "io/argv.py": "another path",
    "micropython/builtin_tstring.py": "invalid template strings are refused", "micropython/extreme_exc.py": CPYTHON,
    "micropython/heapalloc_exc_compressed.py": CPYTHON, "micropython/heapalloc_exc_compressed_emg_exc.py": CPYTHON,
    "micropython/heapalloc_slice.py": "slices always take memory", "micropython/heapalloc_traceback.py": CPYTHON,
    "micropython/io_badlength.py": OWN_LIB, "micropython/meminfo.py": "the .exp file has a pattern in it", "micropython/opt_level_lineno.py": CPYTHON,
    "micropython/test_normalize_newlines.py": "is about MicroPython's own test program",
    "misc/non_compliant.py": CPYTHON, "unicode/bytes_decode_encoding.py": CPYTHON,
}


def cpython(test):
    try:
        env = dict(os.environ, PYTHONPATH=os.path.abspath(SUITE + "/extmod"), PYTHONIOENCODING="utf-8")
        r = subprocess.run([sys.executable, "-BS", os.path.basename(test)], cwd=os.path.dirname(test), env=env,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None
    except subprocess.TimeoutExpired:
        return None


def matches(expected, out):
    if out == expected:
        return True
    # In .exp files a line of ######## stands for any lines.
    if "########" not in expected:
        return False
    pattern = "".join("(.*\n)*?" if l == "########" else re.escape(l) + "\n" for l in expected.rstrip("\n").split("\n"))
    return re.fullmatch(pattern, out) is not None


def main():
    tests = [t for f in FOLDERS for t in sorted(glob.glob(f"{SUITE}/{f}/*.py"))]
    # These need the generator of native machine code, which Plan Π leaves out.
    tests = [t for t in tests if not re.search("/(native|viper)_|/asm|native", t)]
    tests = sorted(glob.glob(COMPAT + "/*.py")) + tests
    tests = [t for t in tests if not ONLY or any(o in t for o in ONLY)]
    with tempfile.TemporaryDirectory() as extra:
        for f in FOLDERS:
            shutil.copytree(f"{SUITE}/{f}", f"{extra}/tests/{f}", ignore=shutil.ignore_patterns("*.exp", "*.mpy", "* *"))
        shutil.copytree("tests/compat", f"{extra}/tests/compat")
        for t in tests if USER else ():
            path = f"{extra}/limits/tests/" + ("compat/" + os.path.basename(t) if t.startswith(COMPAT) else t[len(SUITE) + 1:])
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write("read: /\nwrite: /\nnetwork: yes\n")
        subprocess.run(["make", "-s", "-j8", "KERNEL=build/planpi-tests.elf", "BUNDLE=build/bundle-tests.o",
                        f"ROOT=root {extra}"], check=True, stdout=subprocess.DEVNULL)

    results = {"pass": [], "skip": [], "differs as expected": [], "fail": [], "no reference": []}
    vm = VM("build/planpi-tests.elf", "256M")
    for t in tests:
        name = "compat/" + os.path.basename(t) if t.startswith(COMPAT) else t[len(SUITE) + 1:]
        if " " in name:
            continue
        exp = t + ".exp"
        vm.run("cd /tests/" + os.path.dirname(name))
        vm.send("/tests/" + name)
        try:
            out = vm.wait("planpi:/tests", 60)
            vm.wait("> ")
        except AssertionError as e:
            results["fail"].append(name)
            print("FAIL (hang or crash)", name, str(e)[-300:] if VERBOSE else "")
            vm.close()
            vm = VM("build/planpi-tests.elf", "256M")
            continue
        out = out.encode("latin1").decode("utf-8", "replace")
        out = out.split("\r\n", 1)[1].rsplit("planpi:", 1)[0].replace("\r\n", "\n")
        if out.endswith("SKIP\n") or "SKIP-TOO-LARGE" in out:
            results["skip"].append(name)
            continue
        expected = open(exp, encoding="utf-8").read() if os.path.exists(exp) else cpython(t)
        if expected is None:
            results["no reference"].append(name)
        elif matches(expected.replace("\r\n", "\n"), out) or not expected and re.search(r"\nRan \d+ tests\n\nOK\n$", out):     # unittest uses stderr
            results["pass"].append(name)
        else:
            if name in EXPECTED and not VERBOSE:
                results["differs as expected"].append(name)
                continue
            results["fail"].append(name)
            print("FAIL", name)
            if VERBOSE:
                import difflib
                print("".join(list(difflib.unified_diff(expected.splitlines(1), out.splitlines(1), "expected", "Plan Π", n=1))[:30]))
    vm.close()
    print(", ".join(f"{len(v)} {k}" for k, v in results.items()))
    sys.exit(bool(results["fail"]))


if __name__ == "__main__":
    main()
