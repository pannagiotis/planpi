# Reimplement, because CPython3.3 impl is rather bloated
import os
from collections import namedtuple

_ntuple_diskusage = namedtuple("usage", ("total", "used", "free"))


def rmtree(d, ignore_errors=False, onerror=None, *, onexc=None):
    d = os.fspath(d)
    if ignore_errors:
        try:
            rmtree(d)
        except OSError:
            pass
        return

    import planpi
    if planpi.is_far(d):                        # a link to a folder: only the link goes, not what is in that folder
        try:
            os.rmdir(d)
            return
        except OSError as e:
            if e.errno != 39:
                raise
    for name, type, *_ in os.ilistdir(d):
        path = d + "/" + name
        if type & 0x4000:  # dir
            rmtree(path)
        else:  # file
            os.unlink(path)
    os.rmdir(d)


def copyfileobj(src, dest, length=512):
    if hasattr(src, "readinto"):
        buf = bytearray(length)
        while True:
            sz = src.readinto(buf)
            if not sz:
                break
            if sz == length:
                dest.write(buf)
            else:
                b = memoryview(buf)[:sz]
                dest.write(b)
    else:
        while True:
            buf = src.read(length)
            if not buf:
                break
            dest.write(buf)


def disk_usage(path):
    bit_tuple = os.statvfs(path)
    blksize = bit_tuple[0]  # system block size
    total = bit_tuple[2] * blksize
    free = bit_tuple[3] * blksize
    used = total - free

    return _ntuple_diskusage(total, used, free)


def copyfile(src, dst):
    with open(os.fspath(src), "rb") as s, open(os.fspath(dst), "wb") as d:
        copyfileobj(s, d, 4096)
    return dst


def copy(src, dst):
    if os.path.isdir(dst):
        dst = os.path.join(dst, os.path.basename(src))
    return copyfile(src, dst)


copy2 = copy


def copytree(src, dst, symlinks=False, ignore=None, copy_function=None, ignore_dangling_symlinks=False, dirs_exist_ok=False):
    src = os.fspath(src)
    dst = os.fspath(dst)
    skip = ignore(src, os.listdir(src)) if ignore else ()
    os.makedirs(dst, exist_ok=dirs_exist_ok)
    for e in os.scandir(src):
        if e.name in skip:
            continue
        target = os.path.join(dst, e.name)
        if e.is_dir():
            copytree(e.path, target, symlinks, ignore, copy_function, ignore_dangling_symlinks, dirs_exist_ok)
        else:
            copyfile(e.path, target)
    return dst


def which(cmd, mode=1, path=None):
    for p in (cmd, cmd + ".py", "/bin/" + cmd, "/bin/" + cmd + ".py"):
        if os.path.isfile(p):
            return p


def ignore_patterns(*patterns):
    import fnmatch
    return lambda folder, names: {n for n in names if any([fnmatch.fnmatch(n, p) for p in patterns])}


def move(src, dst):
    if os.path.isdir(dst):
        dst = os.path.join(dst, os.path.basename(src))
    from command import move_tree
    move_tree(os.fspath(src), os.fspath(dst))
    return dst


def get_terminal_size(fallback=None):
    import planpi
    from collections import namedtuple
    return namedtuple("terminal_size", ("columns", "lines"))(*planpi.size())
