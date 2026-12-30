"""From CPython 3.13; see LICENSE.txt and tools/make_library.py."""
__all__ = ("loads", "load", "TOMLDecodeError")

from ._parser import TOMLDecodeError, load, loads

TOMLDecodeError.__module__ = __name__
