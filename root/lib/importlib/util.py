"""Finding modules without importing them."""
import os
import sys


class ModuleSpec:
    def __init__(self, name, origin=None, folder=None):
        self.name, self.origin, self.loader = name, origin, None
        self.submodule_search_locations = folder
        self.parent = name if folder else name.rpartition(".")[0]
        self.has_location = origin is not None


def spec_from_loader(name, loader, *, origin=None, is_package=None):
    spec = ModuleSpec(name, origin, [] if is_package else None)
    spec.loader = loader
    return spec


class _FileLoader:
    def __init__(self, name, path):
        self.name, self.path = name, path

    def exec_module(self, module):
        with open(self.path) as f:
            exec(compile(f.read(), self.path, "exec"), module.__dict__)


def spec_from_file_location(name, location=None, *, loader=None, submodule_search_locations=None):
    spec = ModuleSpec(name, os.fspath(location), submodule_search_locations)
    spec.loader = loader or _FileLoader(name, os.fspath(location))
    return spec


def module_from_spec(spec):
    module = type(sys)(spec.name)
    module.__file__, module.__spec__, module.__loader__ = spec.origin, spec, spec.loader
    if spec.submodule_search_locations is not None:
        module.__path__ = spec.submodule_search_locations[0] if spec.submodule_search_locations else ""
    return module


def find_spec(name, package=None):
    """Where the module is, or None. Plan Π can't import from other places than sys.path."""
    if name.startswith("."):
        rest = name.lstrip(".")
        parts = package.split(".")
        name = ".".join(parts[:len(parts) - (len(name) - len(rest) - 1)] + [rest])
    first, _, rest = name.partition(".")
    if name in sys.modules and not hasattr(sys.modules[name], "__file__") and not hasattr(sys.modules[name], "__path__"):
        return ModuleSpec(name, "built-in")
    for folder in sys.path:
        path = os.path.join(folder, *name.split("."))
        if os.path.isdir(path):
            start = path + "/__init__.py"
            spec = spec_from_file_location(name, start, submodule_search_locations=[path])
            if not os.path.exists(start):
                spec.origin = None
            return spec
        if os.path.exists(path + ".py"):
            return spec_from_file_location(name, path + ".py")
    if not rest:
        try:
            __import__(name)                        # built into Python: nothing runs
            return ModuleSpec(name, "built-in")
        except ImportError:
            pass
    return None
