# Plan Π: os.path, behaving like CPython's posixpath.
import uos as _os

sep = "/"
curdir = "."
pardir = ".."
extsep = "."
altsep, pathsep, defpath, devnull = None, ":", "/bin", "/dev/null"


def _p(p):
    return p.__fspath__() if hasattr(p, "__fspath__") else p


def normcase(p):
    return _p(p)


def isabs(p):
    return _p(p).startswith("/")


def join(a, *rest):
    path = _p(a)
    for b in rest:
        b = _p(b)
        if b.startswith("/"):
            path = b
        elif not path or path.endswith("/"):
            path += b
        else:
            path += "/" + b
    return path


def split(p):
    p = _p(p)
    i = p.rfind("/") + 1
    head, tail = p[:i], p[i:]
    if head and head != "/" * len(head):
        head = head.rstrip("/")
    return head, tail


def dirname(p):
    return split(p)[0]


def basename(p):
    return split(p)[1]


def splitext(p):
    p = _p(p)
    start = p.rfind("/") + 1
    dot = p.rfind(".")
    if dot > start and p[start:dot].strip("."):
        return p[:dot], p[dot:]
    return p, ""


def splitdrive(p):
    return "", _p(p)


def splitroot(p):
    p = _p(p)
    return "", p[:1] if p.startswith("/") else "", p.lstrip("/")


def realpath(p, *, strict=False):
    return abspath(p)


def lexists(p):
    return exists(p)


def samefile(a, b):
    return abspath(a) == abspath(b)


def commonpath(paths):
    paths = [_p(p) for p in paths]
    if not paths:
        raise ValueError("commonpath() arg is an empty sequence")
    if len({isabs(p) for p in paths}) > 1:
        raise ValueError("Can't mix absolute and relative paths")
    parts = [[c for c in p.split("/") if c and c != "."] for p in paths]
    n = 0
    while n < min([len(p) for p in parts]) and all([p[n] == parts[0][n] for p in parts]):
        n += 1
    return ("/" if isabs(paths[0]) else "") + "/".join(parts[0][:n])


def normpath(p):
    p = _p(p)
    if not p:
        return "."
    root = "/" if p.startswith("/") else ""
    if p.startswith("//") and not p.startswith("///"):
        root = "//"
    out = []
    for part in p.split("/"):
        if part in ("", "."):
            continue
        if part != ".." or (not root and not out) or (out and out[-1] == ".."):
            out.append(part)
        elif out:
            out.pop()
    return root + "/".join(out) or "."


def abspath(p):
    return normpath(join(_os.getcwd(), _p(p)))




def relpath(p, start="."):
    a = [x for x in abspath(start).split("/") if x]
    b = [x for x in abspath(p).split("/") if x]
    i = 0
    while i < len(a) and i < len(b) and a[i] == b[i]:
        i += 1
    return "/".join([".."] * (len(a) - i) + b[i:]) or "."


def commonprefix(names):
    if not names:
        return ""
    a, b = min(names), max(names)
    for i, c in enumerate(a):
        if c != b[i]:
            return a[:i]
    return a


def _mode(p):
    try:
        return _os.stat(_p(p))[0]
    except (OSError, ValueError):
        return 0


def exists(p):
    return _mode(p) != 0




def isdir(p):
    return _mode(p) == 0x4000


def isfile(p):
    return _mode(p) == 0x8000


def islink(p):
    """Only folders of other computers, in /far, have links."""
    import planpi
    try:
        return planpi.is_far(_p(p)) and planpi.far_about(_p(p))[0]
    except OSError:
        return False


def getsize(p):
    return _os.stat(_p(p))[6]


def getmtime(p):
    return float(_os.stat(_p(p))[8])


def expanduser(p):
    p = _p(p)
    if p == "~" or p.startswith("~/"):
        return "/" + p[2:]
    return p


def expandvars(p):
    return p
