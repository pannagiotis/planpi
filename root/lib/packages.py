"""Libraries from PyPI: their versions, what they need, and putting them into /home/python. Used by pip.

Nothing in here ever runs a program of a library. The rules are those of the Python Packaging User Guide
(PEP 440 for versions, 503 and 691 for the index, 508 for requirements, 427 for wheels)."""
import hashlib
import json
import os
import re
import sys
import time
import zipfile
from importlib.metadata import Metadata, distributions
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

HOME = "/home/python"
INDEX = "https://pypi.org/simple/"
MAX_INDEX = 12 << 20
MAX_FILE = 64 << 20
# Plan Π has these itself; the ones from PyPI wouldn't work better
PROVIDED = ("typing-extensions", "typing", "dataclasses", "enum34", "contextvars", "pathlib", "argparse")
ENVIRONMENT = {"python_version": "3.10", "python_full_version": "3.10.0", "os_name": "posix", "sys_platform": "planpi", "platform_system": "PlanPi", "platform_release": "",
               "platform_version": "", "platform_machine": "i686", "platform_python_implementation": "MicroPython", "implementation_name": "micropython",
               "implementation_version": "1.29.0", "extra": ""}


class Problem(Exception):
    """Something to tell the user."""


def plain(name):
    return re.sub(r"[-_.]+", "-", name).lower()


# ---- versions ----
_VERSION = re.compile(r"v?(?:(\d+)!)?(\d+(?:\.\d+)*)(?:[-_.]?(alpha|a|beta|b|preview|pre|c|rc)[-_.]?(\d*))?(?:-(\d+)|[-_.]?(post|rev|r)[-_.]?(\d*))?(?:[-_.]?(dev)[-_.]?(\d*))?"
                      r"(?:\+([a-z0-9]+(?:[-_.][a-z0-9]+)*))?")
_PRE = {"alpha": "a", "beta": "b", "c": "rc", "pre": "rc", "preview": "rc"}
_LAST = (9,)


class Version:
    def __init__(self, text):
        m = _VERSION.fullmatch(text.strip().lower())
        if not m:
            raise ValueError("not a version: " + text)
        epoch, release, pre, pre_n, post_a, post, post_n, dev, dev_n, local = m.groups()
        self.text = text.strip()
        self.epoch = int(epoch or 0)
        self.release = tuple([int(n) for n in release.split(".")])
        self.pre = (_PRE.get(pre, pre), int(pre_n or 0)) if pre else None
        self.post = int(post_a) if post_a else int(post_n or 0) if post else None
        self.dev = int(dev_n or 0) if dev else None
        self.local = local
        n = len(self.release)
        while n > 1 and not self.release[n - 1]:
            n -= 1
        self.short = self.release[:n]
        first = (0,) if self.pre is None and self.post is None and dev else (2,) if self.pre is None else (1,) + self.pre
        self.public = (self.epoch, self.short, first, -1 if self.post is None else self.post, _LAST if self.dev is None else (0, self.dev))
        self.key = self.public + (() if local is None else tuple([(1, int(p), "") if p.isdigit() else (0, 0, p) for p in re.split(r"[-_.]", local)]),)

    @property
    def early(self):
        return self.pre is not None or self.dev is not None

    def __str__(self):
        return self.text


_SPEC = re.compile(r"\s*(===|~=|==|!=|<=|>=|<|>)\s*([^\s,;]+)\s*")


def read_specs(text):
    """[(sign, version)] from ">=1.0,!=1.3.*" """
    out = []
    for part in text.strip().strip("()").split(","):
        if part.strip():
            m = _SPEC.fullmatch(part)
            if not m:
                raise ValueError("not a version: " + part.strip())
            sign, version = m.groups()
            if sign != "===":
                Version(version[:-2] if version.endswith(".*") and sign in ("==", "!=") else version)
            out.append((sign, version))
    return out


def _starts(v, text):
    w = Version(text)
    release = v.release + (0,) * (len(w.release) - len(v.release))
    return v.epoch == w.epoch and release[:len(w.release)] == w.release


def fits(v, sign, text):
    if sign == "===":
        return v.text.lower() == text.lower()
    if text.endswith(".*"):
        return _starts(v, text[:-2]) == (sign == "==")
    w = Version(text)
    if sign in ("==", "!="):
        return (v.key == w.key if w.local else v.public == w.public) == (sign == "==")
    if sign == "~=":
        return v.public >= w.public and _starts(v, "%d!%s" % (w.epoch, ".".join([str(n) for n in w.release[:-1]])))
    if sign == "<=":
        return v.public <= w.public
    if sign == ">=":
        return v.public >= w.public
    same = v.epoch == w.epoch and v.short == w.short
    if sign == "<":
        return v.key < w.key and (w.early or not (same and v.early))
    return v.public > w.public and (w.post is not None or not (same and v.post is not None)) and not (same and v.local)


def fits_all(v, specs):
    return all([fits(v, sign, text) for sign, text in specs])


# ---- requirements ----
_WORD = re.compile(r"\s*(\(|\)|===|~=|==|!=|<=|>=|<|>|\"[^\"]*\"|'[^']*'|[A-Za-z_][\w.]*)")


class _Marker:
    """python_version < "3.8" and extra == "x" """

    def __init__(self, text, environment):
        self.words, at, text = [], 0, text.rstrip()
        while at < len(text):
            m = _WORD.match(text, at)
            if not m:
                raise ValueError("can't read: " + text)
            self.words.append(m.group(1))
            at = m.end()
        self.at, self.environment = 0, environment
        self.value = self.either()
        if self.at != len(self.words):
            raise ValueError("can't read: " + text)

    def next(self):
        self.at += 1
        if self.at > len(self.words):
            raise ValueError("it ends too early")
        return self.words[self.at - 1]

    def see(self, word):
        if self.at < len(self.words) and self.words[self.at] == word:
            self.at += 1
            return True
        return False

    def either(self):
        value = self.both()
        while self.see("or"):
            value = self.both() or value
        return value

    def both(self):
        value = self.one()
        while self.see("and"):
            value = self.one() and value
        return value

    def term(self):
        word = self.next()
        if word[0] in "\"'":
            return word[1:-1]
        name = word.replace(".", "_")
        name = {"python_implementation": "platform_python_implementation"}.get(name, name)
        if name not in self.environment:
            raise ValueError("unknown: " + word)
        return self.environment[name]

    def one(self):
        if self.see("("):
            value = self.either()
            if self.next() != ")":
                raise ValueError("a ) is missing")
            return value
        is_extra = self.at < len(self.words) and self.words[self.at] == "extra"
        a, sign = self.term(), self.next()
        if sign == "not":
            if self.next() != "in":
                raise ValueError("in is missing")
            return a not in self.term()
        is_extra = is_extra or self.at < len(self.words) and self.words[self.at] == "extra"
        b = self.term()
        if sign == "in":
            return a in b
        if is_extra:
            a, b = plain(a), plain(b)
        else:
            try:
                return fits(Version(a), sign, b)
            except ValueError:
                pass
        if sign not in ("==", "!=", "<", ">", "<=", ">=", "==="):
            raise ValueError("can't compare")
        return a == b if sign in ("==", "===") else a != b if sign == "!=" else a < b if sign == "<" else a > b if sign == ">" else a <= b if sign == "<=" else a >= b


_REQUIREMENT = re.compile(r"\s*([A-Za-z0-9](?:[\w.-]*[A-Za-z0-9])?)\s*(?:\[([^\]]*)\])?\s*(\([^)]*\)|[^;@]*)(@[^;]*)?(?:;(.*))?")


class Requirement:
    """requests[socks]>=2.0; python_version < "4" """

    def __init__(self, text):
        m = _REQUIREMENT.fullmatch(text.strip())
        if not m:
            raise ValueError("not the name of a library: " + text)
        self.shown, extras, specs, url, self.marker = m.groups()
        if url:
            raise ValueError("%s has to come from another place than the index: %s" % (self.shown, url[1:].strip()))
        self.name = plain(self.shown)
        self.extras = frozenset([plain(e.strip()) for e in (extras or "").split(",") if e.strip()])
        self.specs = read_specs(specs)

    def wanted(self, extras=()):
        """Whether it holds here, for one that was asked for with these extras."""
        if not self.marker:
            return True
        return any([_Marker(self.marker, dict(ENVIRONMENT, extra=e)).value for e in ("",) + tuple(extras)])


def spec_text(specs):
    return ",".join([a + b for a, b in specs])


# ---- the index ----
_WHEEL = re.compile(r"([^-]+)-([^-]+)(?:-(\d[^-]*))?-([^-]+)-([^-]+)-([^-]+)\.whl")
_FOR_US = re.compile(r"py3|py3[0-9]|py310|cp3[0-9]|cp310")


class File:
    """A wheel that could be installed."""

    def __init__(self, name, url, sha256=None, meta=None, python=None):
        m = _WHEEL.fullmatch(name)
        if not m:
            raise ValueError("not a wheel: " + name)
        self.name, self.url, self.sha256, self.meta, self.python = name, url, sha256, meta, python
        self.library, version, build, tags, abi, platform = m.groups()
        self.version = Version(version.replace("_", "-") if "_" in version and "+" not in version else version)
        self.build = int(re.match(r"\d+", build).group()) if build else -1
        self.for_us = any([_FOR_US.fullmatch(t) for t in tags.split(".")])
        self.pure = self.for_us and "none" in abi.split(".") and "any" in platform.split(".")
        # Another one's Python files are the same on every computer; take one for a usual computer
        self.rank = (2 if self.pure else 0) + ("linux" in platform and "86" in platform)

    path = None                                     # when it is on the disk


def _get(url, headers={}):
    try:
        return urlopen(Request(url, headers=headers), timeout=30)
    except OSError as e:
        raise Problem("%s: %s" % (urlsplit(url).hostname, e if getattr(e, "code", None) else getattr(e, "reason", e)))


def _entries(answer, name):
    """The entries of the list "files", one after the other: for some libraries there are thousands."""
    decoder, rest, size, begun = json.JSONDecoder(), "", 0, False
    while True:
        more = answer.read1()
        size += len(more)
        if not more:
            raise ValueError("it ends too early")
        if size > MAX_INDEX:
            raise Problem("the list of %s's versions is too long" % name)
        rest += more.decode("latin-1")              # names with other letters are of no interest here
        if not begun:
            m = re.search(r'"files"\s*:\s*\[', rest)
            if not m:
                rest = rest[-40:]
                continue
            begun, rest = True, rest[m.end():]
        at = 0
        while True:
            while rest[at:at + 1] in (" ", "\n", "\r", "\t", ","):
                at += 1
            if rest[at:at + 1] == "]":
                return
            entry = None
            for n in 1500, 1 << 16:
                try:
                    entry, used = decoder.raw_decode(rest[at:at + n])
                    break
                except ValueError:
                    if at + n >= len(rest) or n > 1500:
                        break
            if entry is None:
                if len(rest) - at > 1 << 16:
                    raise ValueError("an entry is too long")
                break
            at += used
            yield entry
        rest = rest[at:]


class Index:
    def __init__(self, url=INDEX, with_c=False, say=print):
        parts = urlsplit(url)
        if parts.scheme not in ("https", "http") or not parts.hostname:
            raise Problem("not an address: " + url)
        self.url, self.with_c, self.say = url.rstrip("/") + "/", with_c, say
        self._files, self._meta = {}, {}

    def _allowed(self, url):
        if urlsplit(url).scheme != urlsplit(self.url).scheme and urlsplit(url).scheme != "https":
            raise Problem("the index leads to an address that isn't encrypted: " + url)
        return url

    def files(self, name):
        """The files of a library, the best first."""
        if name in self._files:
            return self._files[name]
        try:
            with _get(self.url + name + "/", {"Accept": "application/vnd.pypi.simple.v1+json"}) as answer:
                self._files[name] = self._read_list(name, answer)
                return self._files[name]
        except Problem as e:
            if "404" in str(e):
                raise Problem("there is no library called " + name)
            raise

    def _read_list(self, name, answer):
        out, others, sources, too_new = [], 0, 0, None
        try:
            for f in _entries(answer, name):
                if f.get("yanked"):
                    continue
                if not f["filename"].endswith(".whl"):
                    sources += 1
                    continue
                try:
                    meta = f.get("core-metadata", f.get("dist-info-metadata"))
                    w = File(f["filename"], self._allowed(urljoin(self.url + name + "/", f["url"])), f["hashes"].get("sha256"),
                             meta.get("sha256") if isinstance(meta, dict) else None, f.get("requires-python"))
                    if plain(w.library) != name:
                        continue
                except (ValueError, AttributeError):
                    continue
                if not w.pure and not (self.with_c and w.for_us):
                    others += 1
                    continue
                try:
                    if w.python and not fits_all(Version(ENVIRONMENT["python_full_version"]), read_specs(w.python)):
                        too_new = w
                        continue
                except ValueError:
                    pass
                out.append(w)
        except (ValueError, KeyError, TypeError, AttributeError, RuntimeError):
            raise Problem("%s gave no list of versions that pip can read" % urlsplit(self.url).hostname)
        if not out:
            if too_new:
                raise Problem("%s needs another Python (%s); Plan Π's is like %s" % (name, too_new.python, ENVIRONMENT["python_version"]))
            if others:
                raise Problem("%s has parts in C, which can't work in Plan Π" % name + ("" if self.with_c else ".\n     Some libraries work without them; to try: pip install -c " + name))
            if sources:
                raise Problem("%s has to be installed by a program of its own, and pip in Plan Π runs none" % name)
            raise Problem("%s has no files" % name)
        out.sort(key=lambda w: (w.version.key, w.rank, w.build), reverse=True)
        return out

    def best(self, name, specs):
        """The newest version that fits; one for testers only if there is no other, or if it was asked for."""
        early = any([not t.endswith(".*") and s != "===" and Version(t).early for s, t in specs])
        fitting = [w for w in self.files(name) if fits_all(w.version, specs)]
        for w in fitting:
            if early or not w.version.early:
                return w
        return fitting[0] if fitting else None

    def metadata(self, w):
        """METADATA of a wheel, alone if the index has it."""
        if w.name not in self._meta:
            if w.path is None and w.meta:
                with _get(w.url + ".metadata") as answer:
                    data = answer.read(4 << 20)
                if hashlib.sha256(data).hexdigest() != w.meta:
                    raise Problem("what the index says about %s is not what it should be (wrong checksum)" % w.name)
                self._meta[w.name] = Metadata(data.decode("utf-8", "replace"))
            else:
                self.download(w)
                self._meta[w.name] = Metadata(read_member(w.path, "METADATA"))
        return self._meta[w.name]

    def download(self, w):
        if w.path is not None:
            return
        if not w.sha256:
            raise Problem("the index gives no checksum for " + w.name)
        new = HOME + "/.new"
        os.makedirs(new, exist_ok=True)
        path = new + "/" + w.sha256[:32] + ".whl"
        digest, size = hashlib.sha256(), 0
        self.say("Getting %s ..." % w.name)
        try:
            with _get(w.url) as answer, open(path, "wb") as f:
                while True:
                    data = answer.read1()
                    if not data:
                        break
                    size += len(data)
                    if size > MAX_FILE:
                        raise Problem(w.name + " is too large")
                    digest.update(data)
                    f.write(data)
        except OSError as e:
            raise Problem("%s: %s" % (w.name, "no room" if e.errno == 28 else e))
        if digest.hexdigest() != w.sha256:
            raise Problem("%s is not what it should be (wrong checksum); nothing was installed" % w.name)
        w.path = path


def local_file(path):
    try:
        w = File(os.path.basename(path), path)
    except ValueError as e:
        raise Problem(str(e))
    w.path = path
    return w


def read_member(path, name):
    """A file of the folder ...dist-info in a wheel."""
    try:
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if n.count("/") == 1 and n.endswith(".dist-info/" + name):
                    return z.read(n).decode("utf-8", "replace")
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
        raise Problem("%s is damaged: %s" % (os.path.basename(path), e))
    raise Problem("%s is not a wheel: %s is missing" % (os.path.basename(path), name))


# ---- what is there ----
def installed():
    """{name: Distribution}"""
    out = {}
    for d in distributions([HOME]):
        if d.name and d.version:
            out[plain(d.name)] = d
    return out


def requirements(meta, extras=()):
    out = []
    for text in meta.get_all("Requires-Dist") or ():
        try:
            r = Requirement(text)
            if r.wanted(extras):
                out.append(r)
        except ValueError as e:
            raise Problem("%s: %s" % (meta["Name"], e))
    return out


def choose(roots, index, files={}, upgrade=False):
    """What to install for these Requirements: {name: File}. files: those that were given, by name."""
    there, chosen, extras = installed(), {}, {}
    for _ in range(200):
        wanted, asked, todo, seen = {}, {}, [("", r) for r in roots], set()
        while todo:                                 # everything that is needed with what is chosen now
            who, r = todo.pop(0)
            if r.name in PROVIDED:
                continue
            wanted.setdefault(r.name, []).append((who, r))
            before = asked.get(r.name)
            asked[r.name] = r.extras if before is None else before | r.extras
            if before is not None and before == asked[r.name]:
                continue
            w = chosen.get(r.name)
            if w is not None:
                meta = w.metadata if hasattr(w, "read_text") else index.metadata(w)
                todo += [(r.shown, n) for n in requirements(meta, asked[r.name])]
        changed = False
        for name, list_ in wanted.items():
            specs = [s for _, r in list_ for s in r.specs]
            w = chosen.get(name)
            if w is not None and fits_all(Version(str(w.version)), specs):
                continue
            old = there.get(name)
            if name in files:
                new = files[name] if fits_all(files[name].version, specs) else None
            elif old and fits_all(Version(old.version), specs) and not (upgrade and any([not who for who, _ in list_])):
                new = old
            else:
                new = index.best(name, specs)
            if new is None:
                raise Problem("no version of %s fits: %s" % (name, "; ".join(["%s %s" % (who + " wants" if who else "you want", spec_text(r.specs) or "any") for who, r in list_])))
            if new is w:
                raise Problem("can't find versions that fit together for " + name)
            chosen[name], changed = new, True
        for name in list(chosen):
            if name not in wanted:
                del chosen[name]
        if not changed:
            return {n: w for n, w in chosen.items() if not hasattr(w, "read_text")}
    raise Problem("can't find versions that fit together")


# ---- putting them there ----
def inside(name):
    """The parts of a file's name in an archive or in RECORD, or None if it could lead out of the folder."""
    parts = name.split("/")
    if not name or "\\" in name or any([p in ("", ".", "..") or p[0] == " " or min(p) < " " for p in parts]):
        return None
    return parts


def _targets(z, info_folder):
    """[(ZipInfo, where it goes)], and what is left out"""
    out, left = [], []
    data_folder = info_folder[:-10] + ".data"
    for i in z.infolist():
        if i.is_dir():
            continue
        parts = inside(i.filename)
        if parts is None or parts[0].startswith(".new"):
            raise Problem("%s has a file with a name that isn't allowed: %r" % (info_folder[:-10], i.filename))
        if parts[0] == data_folder:
            if len(parts) < 3 or parts[1] not in ("purelib", "platlib"):
                left.append(i.filename)
                continue
            parts = parts[2:]
        if parts[-1].endswith((".so", ".pyd", ".dylib", ".dll")) or ".so." in parts[-1]:
            left.append(i.filename)
            continue
        if parts[0] == info_folder and parts[-1] in ("RECORD", "RECORD.jws", "RECORD.p7s", "INSTALLER"):
            continue
        name = "/".join(parts)
        if any([len(p.encode()) > 255 for p in parts]) or len((HOME + "/" + name).encode()) > 1000:
            raise Problem("%s has a file with a name that is too long for Plan Π: %s" % (info_folder[:-10], name))
        out.append((i, name))
    return out, left


def prepare(w):
    """Looks into a wheel: (its folder of information, files, left out, size)"""
    try:
        with zipfile.ZipFile(w.path) as z:
            infos = {n.split("/")[0] for n in z.namelist() if n.split("/")[0].endswith(".dist-info")}
            if len(infos) != 1:
                raise Problem(w.name + " is not a wheel")
            info = infos.pop()
            if not re.fullmatch(r"[\w.!+-]+", info) or plain(info[:-10].rsplit("-", 1)[0]) != plain(w.library):
                raise Problem("%s says that it is %s" % (w.name, info[:-10]))
            files, left = _targets(z, info)
            if len({n for _, n in files}) != len(files):
                raise Problem(w.name + " has two files with the same name")
            return info, files, left, sum([i.file_size for i, _ in files])
    except zipfile.BadZipFile as e:
        raise Problem("%s is damaged: %s" % (w.name, e))


def install(wheels, say=print):
    """All or, if something is wrong with one, none."""
    there = installed()
    ready = [(w,) + prepare(w) for w in wheels]
    s = os.statvfs(HOME)
    need = sum([r[4] for r in ready])
    if need > s[0] * s[3]:
        raise Problem("no room: %d KB are needed, and %d KB are free" % (need // 1024, s[0] * s[3] // 1024))
    owned = {}
    for name, d in there.items():
        for f in d.files or ():
            owned[f] = name
    replaced = {plain(w.library) for w in wheels}
    for w, info, files, left, size in ready:
        for _, name in files:
            if owned.get(name) not in replaced and os.path.exists(HOME + "/" + name):
                raise Problem("%s would replace %s/%s, which %s" % (w.library, HOME, name, "belongs to " + owned[name] if name in owned else "didn't come from pip"))
            if owned.setdefault(name, plain(w.library)) not in replaced:
                raise Problem("two libraries have the file " + name)
    new = HOME + "/.new"
    for w, info, files, left, size in ready:        # everything unpacked and checked, before anything is changed
        base = "%s/%s" % (new, plain(w.library))
        try:
            with zipfile.ZipFile(w.path) as z:
                for i, name in files:
                    path = base + "/" + name
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    data = z.read(i)
                    with open(path, "wb") as f:
                        f.write(data)
            with open("%s/%s/RECORD" % (base, info), "w") as f:
                f.write("".join(["%s,,\n" % name for _, name in files] + [info + "/RECORD,,\n"]))
        except OSError as e:
            raise Problem("%s: %s" % (w.name, "no room" if e.errno == 28 else e))
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
            raise Problem("%s is damaged: %s" % (w.name, e))
    for w, info, files, left, size in ready:
        name = plain(w.library)
        if name in there:
            remove(there[name])
        for f in [name for _, name in files] + [info + "/RECORD"]:
            path = HOME + "/" + f
            os.makedirs(os.path.dirname(path), exist_ok=True)
            os.replace("%s/%s/%s" % (new, name, f), path)
        say("Installed %s %s" % (w.library, w.version))
    return [r[2] for r in ready], [r[3] for r in ready]


def remove(d):
    folders = set()
    for name in d.files or ():
        parts = inside(name)
        if parts is None:                           # any program could have changed RECORD
            continue
        try:
            os.remove(HOME + "/" + name)
        except OSError:
            pass
        while len(parts) > 1:
            parts = parts[:-1]
            folders.add("/".join(parts))
    for f in sorted(folders, key=len, reverse=True):
        try:
            os.rmdir(HOME + "/" + f)
        except OSError:
            pass                                    # something else is in it


def clean():
    import shutil
    shutil.rmtree(HOME + "/.new", ignore_errors=True)


# ---- will it work? ----
_IMPORT = re.compile(r"^(?:from ([A-Za-z_]\w*(?:\.\w+)*) import|import ([A-Za-z_][^#;\\\n]*))", re.M)
_META = re.compile(r"^class \w+\(type\)\s*:", re.M)


def _known(name, there, cache):
    """Whether a module can be imported in Plan Π. (Without doing it: nothing of a library runs here.)"""
    if name not in cache:
        first, _, rest = name.partition(".")
        path = name.replace(".", "/")
        found = first in there or os.path.exists("/lib/%s.py" % path) or os.path.isdir("/lib/" + path)
        if not found and not os.path.isdir("/lib/" + first):
            before = sys.path[:]
            sys.path[:] = []                        # only what is part of Python
            try:
                __import__(first)
                found = True
            except ImportError:
                pass
            finally:
                sys.path[:] = before
        cache[name] = found
    return cache[name]


def look(files, there, cache, until):
    """Mistakes that can be seen without running it: [text]. until: time.monotonic() when it has to end"""
    missing, unknown, meta, cut = {}, [], [], False
    for i, name in sorted(files, key=lambda f: (f[1].count("/"), f[1])):
        if time.monotonic() > until:
            cut = True
            break
        if not name.endswith(".py") or re.search(r"(^|/)(tests?|testing|docs?|examples?|benchmarks?)/|(^|/)(conftest|test_\w+|setup)\.py$|(^|/)__main__\.py$", name):
            continue
        try:
            with open(HOME + "/" + name, "rb") as f:
                text = f.read().decode("utf-8", "replace")
        except OSError:
            continue
        try:
            compile(text, name, "exec")
        except SyntaxError:
            unknown.append(name)
        except (MemoryError, RuntimeError):         # too large or too deep to see
            pass
        for m in _IMPORT.finditer(text):
            for module in [m.group(1)] if m.group(1) else [p.split(" as ")[0].strip() for p in m.group(2).split(",")]:
                if re.fullmatch(r"\w+(\.\w+)*", module) and not _known(module, there, cache):
                    missing.setdefault(module, []).append(name)
        if _META.search(text):
            meta.append(name)
    out = []
    if cut:
        out.append("it is so large that not everything in it was looked at")
    if missing:
        out.append("it uses what Plan Π doesn't have: " + ", ".join(sorted(missing)))
    if meta:
        out.append("it uses metaclasses, which Plan Π's Python doesn't have (%s)" % meta[0])
    if unknown:
        out.append("Plan Π's Python can't read %s%s" % (unknown[0], " and %d more" % (len(unknown) - 1) if len(unknown) > 1 else ""))
    return out
