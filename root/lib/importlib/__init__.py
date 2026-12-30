"""Importing by name."""
import sys


def import_module(name, package=None):
    if name.startswith("."):
        if not package:
            raise TypeError("the 'package' argument is required to perform a relative import for %r" % name)
        rest = name.lstrip(".")
        parts = package.split(".")
        up = len(name) - len(rest) - 1
        if up >= len(parts):
            raise ImportError("attempted relative import beyond top-level package")
        name = ".".join(parts[:len(parts) - up] + ([rest] if rest else []))
    __import__(name)
    return sys.modules[name]


def reload(module):
    name = module.__name__
    del sys.modules[name]
    return import_module(name)


def invalidate_caches():
    pass


def _from_meta_path(name):
    """For Python itself: a module that one of the finders in sys.meta_path can make, or None."""
    for finder in sys.meta_path:
        spec = finder.find_spec(name, None, None) if hasattr(finder, "find_spec") else None
        if spec is None or spec.loader is None:
            continue
        module = spec.loader.create_module(spec) if hasattr(spec.loader, "create_module") else None
        if module is None:
            module = type(sys)(name)
        sys.modules[name] = module
        if hasattr(spec.loader, "exec_module"):
            try:
                spec.loader.exec_module(module)
            except BaseException:
                sys.modules.pop(name, None)
                raise
        return sys.modules[name]
    return None
