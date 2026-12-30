"""Texts about exceptions. The lines of a traceback are only there together with its exception."""
import io
import sys


def _parts(kind, value):
    """An exception can be given alone, or as in old programs its class, itself and the traceback."""
    return kind if isinstance(kind, BaseException) else value


def format_exception(kind, value=None, tb=None, limit=None, chain=True):
    e = _parts(kind, value)
    if e is None:
        return ["NoneType: None\n"]
    out = io.StringIO()
    sys.print_exception(e, out)
    return out.getvalue().splitlines(True)


def format_exception_only(kind, value=None):
    e = _parts(kind, value)
    text, name = str(e), type(e).__name__
    return [name + (": " + text if text else "") + "\n"]


def print_exception(kind, value=None, tb=None, limit=None, file=None, chain=True):
    (file or sys.stderr).write("".join(format_exception(kind, value)))


def print_exc(limit=None, file=None, chain=True):
    print_exception(sys.exc_info()[1], file=file)


def format_exc(limit=None, chain=True):
    return "".join(format_exception(sys.exc_info()[1]))


def format_tb(tb, limit=None):
    return []


extract_tb = extract_stack = format_stack = lambda *args, **kw: []


def print_tb(tb, limit=None, file=None):
    pass


def print_stack(f=None, limit=None, file=None):
    pass


def format_list(frames):
    return []


def clear_frames(tb):
    pass
