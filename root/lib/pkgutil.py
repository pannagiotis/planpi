"""What is in packages."""
import os
import sys
from collections import namedtuple

ModuleInfo = namedtuple("ModuleInfo", "module_finder name ispkg")


def get_data(package, resource):
    module = sys.modules.get(package) or __import__(package, None, None, ["x"])
    if not getattr(module, "__file__", None):
        return None
    with open(os.path.join(os.path.dirname(module.__file__), *resource.split("/")), "rb") as f:
        return f.read()


def iter_modules(path=None, prefix=""):
    seen = set()
    for folder in sys.path if path is None else [path] if isinstance(path, str) else path:
        try:
            names = sorted(os.listdir(folder or "."))
        except OSError:
            continue
        for n in names:
            package = os.path.isfile(os.path.join(folder, n, "__init__.py"))
            name = n if package else n[:-3] if n.endswith(".py") else ""
            if name.isidentifier() and name != "__init__" and name not in seen:
                seen.add(name)
                yield ModuleInfo(None, prefix + name, package)


def walk_packages(path=None, prefix="", onerror=None):
    for info in iter_modules(path, prefix):
        yield info
        if info.ispkg:
            try:
                module = __import__(info.name, None, None, ["x"])
            except Exception as e:
                if onerror:
                    onerror(info.name)
                elif not isinstance(e, ImportError):
                    raise
                continue
            for inner in walk_packages(module.__path__, info.name + ".", onerror):
                yield inner


def extend_path(path, name):
    return path


def resolve_name(name):
    module, _, attrs = name.partition(":")
    if attrs or ":" in name:
        x = __import__(module, None, None, ["x"])
        for a in attrs.split(".") if attrs else ():
            x = getattr(x, a)
        return x
    parts = name.split(".")
    x = __import__(parts[0])
    for n, a in enumerate(parts[1:], 2):
        try:
            x = __import__(".".join(parts[:n]), None, None, ["x"])
        except ImportError:
            x = getattr(x, a)
    return x
