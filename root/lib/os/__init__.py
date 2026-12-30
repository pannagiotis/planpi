# Plan Π: the built-in os module plus what Python programs commonly expect.
import planpi as _planpi
from uos import *
import uos as _os
from collections import namedtuple as _namedtuple

name = "posix"
linesep = "\n"
curdir = "."
pardir = ".."
extsep = "."
environ = {"HOME": "/", "PATH": "/bin", "PWD": getcwd()}

stat_result = _namedtuple("stat_result", ("st_mode", "st_ino", "st_dev", "st_nlink", "st_uid", "st_gid",
                                          "st_size", "st_atime", "st_mtime", "st_ctime"))


def _path(p):
    return p.__fspath__() if hasattr(p, "__fspath__") else p


fspath = _path


class PathLike:
    def __class_subclasscheck__(cls, other):
        return cls is PathLike and hasattr(other, "__fspath__")

    def __class_getitem__(cls, item):
        return cls


def fsdecode(p):
    p = _path(p)
    return p.decode() if isinstance(p, bytes) else p


def fsencode(p):
    p = _path(p)
    return p.encode() if isinstance(p, str) else p


terminal_size = _namedtuple("terminal_size", ("columns", "lines"))


def get_terminal_size(fd=None):
    return terminal_size(_planpi.WIDTH, _planpi.HEIGHT)


def cpu_count():
    return 1


def access(p, mode):
    """Only whether it is there: what a program may do shows when it does it."""
    return path.exists(p)


F_OK, X_OK, W_OK, R_OK = 0, 1, 2, 4
sep, altsep, pathsep, devnull, defpath = "/", None, ":", "/dev/null", "/bin"

from . import path


def stat(p):
    return stat_result(*_os.stat(_path(p)))


lstat = stat


def listdir(p="."):
    return _os.listdir(_path(p))


def chdir(p):
    _os.chdir(_path(p))


def mkdir(p, mode=0o777):
    _os.mkdir(_path(p))


def remove(p):
    _os.remove(_path(p))


unlink = remove


def rmdir(p):
    _os.rmdir(_path(p))


def rename(a, b):
    _os.rename(_path(a), _path(b))


replace = rename


def makedirs(p, mode=0o777, exist_ok=False):
    p = _path(p)
    if exist_ok and path.isdir(p):
        return
    head, tail = path.split(p)
    if not tail:
        head, tail = path.split(head)
    if head and tail and not path.exists(head):
        makedirs(head, exist_ok=True)
    try:
        mkdir(p)
    except OSError:
        if not exist_ok or not path.isdir(p):
            raise


def walk(top, topdown=True, onerror=None, followlinks=False):
    top = _path(top)
    try:
        entries = list(_os.ilistdir(top))
    except OSError as e:
        if onerror:
            onerror(e)
        return
    dirs = [e[0] for e in entries if e[1] == 0x4000]
    if not followlinks and dirs and _planpi.is_far(top):        # as elsewhere: links to folders are named, but not looked into
        links = {d for d in dirs if path.islink(path.join(top, d))}
    else:
        links = ()
    files = [e[0] for e in entries if e[1] != 0x4000]
    if topdown:
        yield top, dirs, files
    for d in dirs:
        if d not in links:
            yield from walk(path.join(top, d), topdown, onerror, followlinks)
    if not topdown:
        yield top, dirs, files


class DirEntry:
    def __init__(self, folder, entry):
        self.name = entry[0]
        self.path = path.join(folder, entry[0])
        self._dir = entry[1] == 0x4000

    def is_dir(self):
        return self._dir

    def is_file(self):
        return not self._dir

    def stat(self):
        return stat(self.path)

    def __repr__(self):
        return "<DirEntry %r>" % self.name


def scandir(p="."):
    return iter([DirEntry(_path(p), e) for e in _os.ilistdir(_path(p))])


def getenv(key, default=None):
    return environ.get(key, default)


def getpid():
    return _planpi.getpid()


def kill(pid, sig=9):
    if not _planpi.kill(pid):
        raise OSError(3, "No such process")


def system(command):
    import subprocess
    return subprocess.call(command, shell=True)


def _exit(status):
    import sys
    sys.exit(status)


def sync():
    """Waits until all files are on the disk."""
    _planpi.sync()


def fsync(fd):
    if not _planpi.sync():
        raise OSError(5, "the files cannot be saved")


SEEK_SET, SEEK_CUR, SEEK_END = 0, 1, 2
_Environ = type(environ)
