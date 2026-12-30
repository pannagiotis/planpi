"""Paths as objects: Path("/home") / "documents" """
import errno
import os
import re

_WILD = {}


def _pattern(text):
    """A pattern for one name."""
    if text not in _WILD:
        import fnmatch
        _WILD[text] = re.compile(fnmatch.translate(text))
    return _WILD[text]


class PurePath:
    def __init__(self, *segments):
        path = ""
        for s in segments:
            s = os.fspath(s)
            if not isinstance(s, str):
                raise TypeError("argument should be a str or an os.PathLike object, not %r" % type(s).__name__)
            path = s if s.startswith("/") else path + "/" + s if path else s
        parts = [p for p in path.split("/") if p and p != "."]
        self._path = "/" + "/".join(parts) if path.startswith("/") else "/".join(parts) or "."

    def __truediv__(self, other):
        try:
            return type(self)(self._path, other)
        except TypeError:
            return NotImplemented

    def __rtruediv__(self, other):
        return type(self)(other, self._path)

    def joinpath(self, *others):
        return type(self)(self._path, *others)

    def with_segments(self, *segments):
        return type(self)(*segments)

    def __fspath__(self):
        return self._path

    __str__ = as_posix = __fspath__

    def __repr__(self):
        return "%s('%s')" % ("PosixPath" if isinstance(self, Path) else "PurePosixPath", self._path)

    def __bytes__(self):
        return self._path.encode()

    def __hash__(self):
        return hash(self._path)

    def __eq__(self, other):
        return isinstance(other, PurePath) and self._path == other._path

    def __lt__(self, other):
        return self.parts < other.parts if isinstance(other, PurePath) else NotImplemented

    def __le__(self, other):
        return self.parts <= other.parts if isinstance(other, PurePath) else NotImplemented

    def __gt__(self, other):
        return self.parts > other.parts if isinstance(other, PurePath) else NotImplemented

    def __ge__(self, other):
        return self.parts >= other.parts if isinstance(other, PurePath) else NotImplemented

    @property
    def root(self):
        return "/" if self._path[0] == "/" else ""

    anchor = root
    drive = ""

    @property
    def parts(self):
        rest = tuple([p for p in self._path.split("/") if p and p != "."])
        return ("/",) + rest if self._path[0] == "/" else rest

    @property
    def parent(self):
        head, slash, tail = self._path.rpartition("/")
        return type(self)(head if head else "/" if slash else ".")

    @property
    def parents(self):
        out, p = [], self
        while p.parent != p:
            p = p.parent
            out.append(p)
        return tuple(out)

    @property
    def name(self):
        return "" if self._path in ("/", ".") else self._path.rpartition("/")[2]

    @property
    def suffix(self):
        i = self.name.rfind(".")
        return self.name[i:] if 0 < i < len(self.name) - 1 else ""

    @property
    def suffixes(self):
        name = self.name
        return [] if name.endswith(".") else ["." + s for s in name.lstrip(".").split(".")[1:]]

    @property
    def stem(self):
        name, suffix = self.name, self.suffix
        return name[:-len(suffix)] if suffix else name

    def with_name(self, name):
        if not self.name or not name or "/" in name or name == ".":
            raise ValueError("%r has an empty name" % self if not self.name else "Invalid name %r" % name)
        return self.parent / name

    def with_stem(self, stem):
        return self.with_name(stem + self.suffix)

    def with_suffix(self, suffix):
        if suffix and (suffix[0] != "." or suffix == "." or "/" in suffix):
            raise ValueError("Invalid suffix %r" % suffix)
        return self.with_name(self.stem + suffix)

    def is_absolute(self):
        return self._path[0] == "/"

    def relative_to(self, other, *more, walk_up=False):
        other = type(self)(other, *more)
        mine, theirs, up = self.parts, other.parts, 0
        while mine[:len(theirs) - up] != theirs[:len(theirs) - up]:
            up += 1
        if up and not walk_up or self.is_absolute() != other.is_absolute():
            raise ValueError("%r is not in the subpath of %r" % (self._path, other._path))
        return type(self)(*([".."] * up + list(mine[len(theirs) - up:])))

    def is_relative_to(self, other, *more):
        parts = type(self)(other, *more).parts
        return self.parts[:len(parts)] == parts

    def as_uri(self):
        if not self.is_absolute():
            raise ValueError("relative path can't be expressed as a file URI")
        from urllib.parse import quote
        return "file://" + quote(self._path)

    def match(self, pattern, *, case_sensitive=None):
        wanted, mine = PurePath(pattern).parts, self.parts
        if not wanted:
            raise ValueError("empty pattern")
        if len(wanted) > len(mine) or pattern.startswith("/") and len(wanted) != len(mine):
            return False
        return all([_pattern(w).match(m) for w, m in zip(wanted, mine[-len(wanted):])])


class Path(PurePath):
    @classmethod
    def cwd(cls):
        return cls(os.getcwd())

    @classmethod
    def home(cls):
        return cls(os.path.expanduser("~"))

    def absolute(self):
        return type(self)(os.getcwd(), self._path)

    def resolve(self, strict=False):
        path = type(self)(os.path.abspath(self._path))
        if strict:
            path.stat()
        return path

    def expanduser(self):
        return type(self)(os.path.expanduser(self._path))

    def open(self, mode="r", buffering=-1, encoding=None, errors=None, newline=None):
        return open(self._path, mode, encoding=encoding)

    def exists(self, *, follow_symlinks=True):
        return os.path.exists(self._path)

    def is_dir(self, *, follow_symlinks=True):
        return os.path.isdir(self._path)

    def is_file(self, *, follow_symlinks=True):
        return os.path.isfile(self._path)

    def is_symlink(self):
        return False

    is_mount = is_socket = is_fifo = is_block_device = is_char_device = is_junction = is_symlink

    def samefile(self, other):
        return os.path.samefile(self._path, other)

    def stat(self, *, follow_symlinks=True):
        return os.stat(self._path)

    lstat = stat

    def chmod(self, mode):
        pass

    def mkdir(self, mode=0o777, parents=False, exist_ok=False):
        try:
            os.mkdir(self._path)
        except OSError as e:
            if e.errno == errno.ENOENT and parents and self.parent != self:
                self.parent.mkdir(parents=True, exist_ok=True)
                self.mkdir(exist_ok=exist_ok)
            elif not exist_ok or not self.is_dir():
                raise

    def iterdir(self):
        for name in os.listdir(self._path):
            yield self / name

    def walk(self, top_down=True, on_error=None, follow_symlinks=False):
        for folder, folders, files in os.walk(self._path, top_down, on_error):
            yield type(self)(folder), folders, files

    def _find(self, parts):
        if not parts:
            yield self
            return
        first, rest = parts[0], parts[1:]
        if first == "**":
            yield from self._find(rest)
            if self.is_dir():
                for p in self.iterdir():
                    if p.is_dir():
                        yield from p._find(parts)
        elif first == ".." or not any([c in first for c in "*?["]):
            p = self / first
            if p.exists():
                yield from p._find(rest)
        elif self.is_dir():
            for p in self.iterdir():
                if _pattern(first).match(p.name) and (not rest or p.is_dir()):
                    yield from p._find(rest)

    def glob(self, pattern, *, case_sensitive=None, recurse_symlinks=False):
        """What is in here and fits: *, ?, [abc], and ** for folders in folders."""
        pattern = os.fspath(pattern)
        if not pattern:
            raise ValueError("Unacceptable pattern: ''")
        if pattern.startswith("/"):
            raise NotImplementedError("Non-relative patterns are unsupported")
        parts, seen = [p for p in pattern.split("/") if p and p != "."], set()
        for p in self._find(parts):
            if p._path not in seen:
                seen.add(p._path)
                yield p

    def rglob(self, pattern, **kw):
        return self.glob("**/" + os.fspath(pattern), **kw)

    def read_bytes(self):
        with open(self._path, "rb") as f:
            return f.read()

    def read_text(self, encoding=None, errors=None, newline=None):
        with open(self._path, encoding=encoding) as f:
            return f.read()

    def write_bytes(self, data):
        with open(self._path, "wb") as f:
            return f.write(data)

    def write_text(self, data, encoding=None, errors=None, newline=None):
        with open(self._path, "w", encoding=encoding) as f:
            return f.write(data)

    def touch(self, mode=0o666, exist_ok=True):
        if self.exists():
            if not exist_ok:
                raise OSError(errno.EEXIST)
            return
        with open(self._path, "w"):
            pass

    def rename(self, target):
        os.rename(self._path, os.fspath(target))
        return type(self)(target)

    replace = rename

    def unlink(self, missing_ok=False):
        try:
            os.remove(self._path)
        except OSError as e:
            if not (missing_ok and e.errno == errno.ENOENT):
                raise

    def rmdir(self):
        os.rmdir(self._path)


PosixPath, PurePosixPath = Path, PurePath
