"""Snapshots: how all files were at some moment. /snapshots/2026/1231 is the one of a day, /snapshots/2026/1231-1 one that
somebody asked for. They are folders that can only be read. What is in /tmp isn't there."""
import os
import time

import planpi

TOP = "/snapshots"


def every():
    """The folders of all snapshots, the oldest first."""
    found = []
    if os.path.isdir(TOP):
        for year in os.listdir(TOP):
            for name in os.listdir(f"{TOP}/{year}"):
                path = f"{TOP}/{year}/{name}"
                found.append((os.stat(path).st_mtime, path))
    return [path for _, path in sorted(found)]


def when(path):
    """When a snapshot was made, or a file was changed."""
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(os.stat(path).st_mtime))


def inside(path):
    """The snapshot that path is in and its name there, or None."""
    parts = path.split("/")
    return ("/".join(parts[:4]), "/" + "/".join(parts[4:])) if path.startswith(TOP + "/") and len(parts) > 3 else None


def versions(path):
    """Where path is in the snapshots, the oldest first; of those that are the same, only the first. For a folder: all."""
    path = os.path.abspath(path)
    if inside(path):
        path = inside(path)[1]
    out, last = [], None
    for one in every():
        there = one + path if path != "/" else one
        try:
            about = os.stat(there)
        except OSError:
            last = None                     # it wasn't there; if it comes again, that counts
            continue
        this = None if os.path.isdir(there) else (about.st_mtime, about.st_size)
        # Two versions within one second can have the same size; reading small ones is quick.
        if this is None or this != last or (about.st_size < 65536 and not same(out[-1], there)):
            out.append(there)
        last = this
    return out


def days_back(days):
    """The last snapshot that was made so many days ago, or before that; None if there is none that old. 0: the last one."""
    day = time.localtime(time.time() - days * 86400)[:3]
    return next((one for one in every()[::-1] if time.localtime(os.stat(one).st_mtime)[:3] <= day), None)


def same(a, b):
    """Whether two files hold the same."""
    try:
        if os.stat(a).st_size != os.stat(b).st_size:
            return False
        with open(a, "rb") as f, open(b, "rb") as g:
            while True:
                one = f.read(65536)
                if one != g.read(65536):
                    return False
                if not one:
                    return True
    except OSError:
        return False


def bring_back(*those):
    """Puts earlier versions of files or folders where they were. A snapshot of how it is now is made first, whose folder is returned."""
    from command import copy_tree
    kept = planpi.snapshot()
    for there in those:
        now = inside(there)[1]
        os.makedirs(os.path.dirname(now), exist_ok=True)
        if os.path.isdir(there):
            copy_tree(there, now)
            continue
        with open(there, "rb") as f, open(now, "wb") as out:
            while True:
                data = f.read(262144)
                if not data:
                    break
                out.write(data)
    return kept
