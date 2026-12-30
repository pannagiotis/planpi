"""What is known about the libraries that pip installed."""
import os
import re
import sys


class PackageNotFoundError(ImportError):
    def __init__(self, name):
        super().__init__("No package metadata was found for " + name)
        self.name = name


def _plain(name):
    return re.sub(r"[-_.]+", "-", name).lower()


class Metadata:
    """The headers of the file METADATA."""

    def __init__(self, text):
        self._items = []
        head, _, self._body = text.replace("\r\n", "\n").partition("\n\n")
        for line in head.split("\n"):
            if line[:1] in (" ", "\t") and self._items:
                self._items[-1] = self._items[-1][0], self._items[-1][1] + "\n" + line.strip()
            elif ":" in line:
                name, _, value = line.partition(":")
                self._items.append((name.strip(), value.strip()))

    def get_all(self, name, default=None):
        return [v for k, v in self._items if k.lower() == name.lower()] or default

    def get(self, name, default=None):
        return self.get_all(name, [default])[0]

    def __getitem__(self, name):
        return self.get(name)

    def __contains__(self, name):
        return self.get_all(name) is not None

    def keys(self):
        return [k for k, _ in self._items]

    def __iter__(self):
        return iter(self.keys())

    def items(self):
        return list(self._items)

    def get_payload(self):
        return self._body


class Distribution:
    def __init__(self, folder):
        self._path = folder
        self._metadata = None

    def read_text(self, name):
        try:
            with open(self._path + "/" + name) as f:
                return f.read()
        except OSError:
            return None

    @property
    def metadata(self):
        if self._metadata is None:
            self._metadata = Metadata(self.read_text("METADATA") or "")
        return self._metadata

    @property
    def name(self):
        return self.metadata["Name"]

    @property
    def version(self):
        return self.metadata["Version"]

    @property
    def requires(self):
        return self.metadata.get_all("Requires-Dist")

    @property
    def entry_points(self):
        out, group = EntryPoints(), None
        for line in (self.read_text("entry_points.txt") or "").splitlines():
            line = line.partition("#")[0].strip()
            if line.startswith("["):
                group = line.strip("[] ")
            elif "=" in line:
                name, _, value = line.partition("=")
                out.append(EntryPoint(name.strip(), value.strip(), group))
        return out

    @property
    def files(self):
        text = self.read_text("RECORD")
        return None if text is None else [line.rsplit(",", 2)[0].strip('"') for line in text.splitlines() if line]


class EntryPoint:
    def __init__(self, name, value, group):
        self.name, self.value, self.group = name, value, group

    def load(self):
        from importlib import import_module
        module, _, attribute = self.value.partition("[")[0].strip().partition(":")
        found = import_module(module.strip())
        for part in attribute.strip().split(".") if attribute.strip() else ():
            found = getattr(found, part)
        return found

    def __repr__(self):
        return "EntryPoint(name=%r, value=%r, group=%r)" % (self.name, self.value, self.group)


class EntryPoints(list):
    def select(self, **wanted):
        return EntryPoints([e for e in self if all([getattr(e, k) == v for k, v in wanted.items()])])

    @property
    def names(self):
        return {e.name for e in self}

    @property
    def groups(self):
        return {e.group for e in self}


def distributions(path=None):
    seen = set()
    for folder in sys.path if path is None else path:
        try:
            names = sorted(os.listdir(folder or "."))
        except OSError:
            continue
        for name in names:
            if name.endswith(".dist-info"):
                plain = _plain(name[:-10].rsplit("-", 1)[0])
                if plain not in seen:
                    seen.add(plain)
                    yield Distribution(os.path.join(folder, name))


def distribution(name):
    for folder in sys.path:
        try:
            names = os.listdir(folder or ".")
        except OSError:
            continue
        for n in names:
            if n.endswith(".dist-info") and _plain(n[:-10].rsplit("-", 1)[0]) == _plain(name):
                return Distribution(os.path.join(folder, n))
    raise PackageNotFoundError(name)


def version(name):
    return distribution(name).version


def metadata(name):
    return distribution(name).metadata


def requires(name):
    return distribution(name).requires


def files(name):
    return distribution(name).files


class EntryPoints(list):
    """All of them; select(group="console_scripts") gives some."""

    def select(self, **want):
        return EntryPoints([e for e in self if all([getattr(e, k) == v for k, v in want.items()])])

    def __getitem__(self, name):
        for e in self:
            if isinstance(name, str) and e.name == name:
                return e
        if isinstance(name, str):
            raise KeyError(name)
        return list.__getitem__(self, name)

    @property
    def names(self):
        return {e.name for e in self}

    @property
    def groups(self):
        return {e.group for e in self}


def entry_points(**wanted):
    out = EntryPoints()
    for d in distributions():
        out += d.entry_points
    return out.select(**wanted) if wanted else out


def packages_distributions():
    out = {}
    for d in distributions():
        for f in d.files or ():
            top = f.partition("/")[0]
            if top.endswith(".py"):
                top = top[:-3]
            if "." not in top and d.name not in out.setdefault(top, []):
                out[top].append(d.name)
    return out
