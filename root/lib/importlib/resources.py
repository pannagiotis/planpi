"""Files that come with a package."""
from contextlib import contextmanager
from importlib import import_module
from pathlib import Path


def files(package):
    module = import_module(package) if isinstance(package, str) else package
    if hasattr(module, "__path__"):
        return Path(module.__path__ if isinstance(module.__path__, str) else module.__path__[0])
    return Path(module.__file__).parent


@contextmanager
def as_file(path):
    yield path


def read_text(package, name, encoding="utf-8", errors="strict"):
    return open_binary(package, name).read().decode(encoding, errors)


def read_binary(package, name):
    return open_binary(package, name).read()


def open_binary(package, name):
    return open(str(files(package) / name), "rb")


def open_text(package, name, encoding="utf-8", errors="strict"):
    return open(str(files(package) / name), encoding=encoding)


def path(package, name):
    return as_file(files(package) / name)


def is_resource(package, name):
    return (files(package) / name).is_file()


def contents(package):
    return [p.name for p in files(package).iterdir()]
