"""How modules are found: as .py files, in the folders of sys.path."""
from importlib.util import ModuleSpec, _FileLoader as SourceFileLoader

SOURCE_SUFFIXES = [".py"]
EXTENSION_SUFFIXES = BYTECODE_SUFFIXES = []


def all_suffixes():
    return SOURCE_SUFFIXES
