"""Files by pattern."""
import os
import fnmatch


def has_magic(s):
    return any([c in s for c in "*?["])


def escape(path):
    return "".join(["[" + c + "]" if c in "*?[" else c for c in path])


def _names(folder):
    try:
        return os.listdir(folder or ".")
    except OSError:
        return []


def _walk(folder, hidden):
    yield folder
    for n in _names(folder):
        p = os.path.join(folder, n) if folder else n
        if (hidden or not n.startswith(".")) and os.path.isdir(p):
            yield from _walk(p, hidden)


def _match(folder, parts, recursive, hidden):
    if not parts:
        yield folder
        return
    part, rest = parts[0], parts[1:]
    if part == "**" and recursive:
        for f in _walk(folder, hidden):
            if rest:
                yield from _match(f, rest, recursive, hidden)
            else:
                yield f if f else ""
                for n in _names(f):
                    p = os.path.join(f, n) if f else n
                    if (hidden or not n.startswith(".")) and not os.path.isdir(p):
                        yield p
    elif has_magic(part):
        for n in _names(folder):
            if (hidden or part.startswith(".") or not n.startswith(".")) and fnmatch.fnmatchcase(n, part):
                p = os.path.join(folder, n) if folder else n
                if not rest or os.path.isdir(p):
                    yield from _match(p, rest, recursive, hidden)
    else:
        p = os.path.join(folder, part) if folder else part
        if os.path.exists(p):
            yield from _match(p, rest, recursive, hidden)


def iglob(pathname, *, root_dir=None, recursive=False, include_hidden=False):
    folder = "/" if pathname.startswith("/") else ""
    parts = [p for p in pathname.split("/") if p]
    seen = set()
    base = root_dir if root_dir and not folder else ""
    for p in _match(folder or base, parts, recursive, include_hidden):
        if base:
            p = p[len(base):].lstrip("/")
        if pathname.endswith("/") and p:
            p += "/"
        if p and p not in seen:
            seen.add(p)
            yield p


def glob(pathname, *, root_dir=None, recursive=False, include_hidden=False):
    return list(iglob(pathname, root_dir=root_dir, recursive=recursive, include_hidden=include_hidden))
