"""Functions to call when the program ends."""
import sys

_functions = []
_before = None


def register(f, *args, **kw):
    global _before
    if not _functions:
        _before = sys.atexit(_run_exitfuncs)        # there is room for one; it may be somebody else's
        if _before is _run_exitfuncs:
            _before = None
    _functions.append((f, args, kw))
    return f


def unregister(f):
    _functions[:] = [e for e in _functions if e[0] != f]


def _clear():
    _functions.clear()


def _ncallbacks():
    return len(_functions)


def _run_exitfuncs():
    while _functions:
        f, args, kw = _functions.pop()
        try:
            f(*args, **kw)
        except Exception as e:
            sys.print_exception(e, sys.stderr)
    if _before:
        _before()
