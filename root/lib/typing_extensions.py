"""Newer names of typing; Plan Π's typing has all of them."""
import typing
from typing import *
from typing import Generic, NamedTuple, NewType, ParamSpec, Protocol, Text, TypeAliasType, TypedDict, TypeVar, TypeVarTuple, TYPE_CHECKING
from typing import assert_never, assert_type, cast, dataclass_transform, final, get_args, get_origin, get_type_hints, overload, override, reveal_type, runtime_checkable
from warnings import deprecated

runtime = runtime_checkable


class Sentinel:
    def __init__(self, name, repr=None):
        self._name, self._repr = name, repr

    def __repr__(self):
        return self._repr or "<%s>" % self._name


def __getattr__(name):
    return getattr(typing, name)
