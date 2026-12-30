# Plan Π: enough of typing for annotated programs to run; nothing is checked.
TYPE_CHECKING = False


class _Hint:
    __slots__ = ()
    __origin__ = None
    __args__ = ()

    def __init__(self, name="Any"):
        self._name = name

    def __getitem__(self, item):
        return self

    def __call__(self, *args, **kw):
        return self

    def __or__(self, other):
        return self

    __ror__ = __or__

    def __repr__(self):
        return "typing." + self._name


class Generic:
    def __class_getitem__(cls, item):
        return cls


class Protocol:
    def __class_getitem__(cls, item):
        return cls


class _NamedTuple(tuple):
    def __init_subclass__(cls):
        names = tuple(cls.__annotations__)
        body = cls.__dict__
        cls._fields = names
        cls._field_defaults = {n: body[n] for n in names if n in body}
        for i, n in enumerate(names):
            setattr(cls, n, property(lambda self, i=i: self[i]))

    def __new__(cls, *args, **kw):
        names = cls._fields
        if len(args) > len(names):
            raise TypeError("%s.__new__() takes %d positional arguments but %d were given" % (cls.__name__, len(names) + 1, len(args) + 1))
        values = list(args)
        for n in names[len(args):]:
            if n in kw:
                values.append(kw.pop(n))
            elif n in cls._field_defaults:
                values.append(cls._field_defaults[n])
            else:
                raise TypeError("%s.__new__() missing required argument: %r" % (cls.__name__, n))
        if kw:
            raise TypeError("%s.__new__() got an unexpected keyword argument %r" % (cls.__name__, list(kw)[0]))
        return tuple.__new__(cls, values)

    def __init__(self, *args, **kw):
        pass

    @classmethod
    def _make(cls, values):
        return cls(*values)

    def _asdict(self):
        return dict(zip(self._fields, self))

    def _replace(self, **kw):
        return type(self)(**(self._asdict() | kw))

    def __repr__(self):
        return "%s(%s)" % (type(self).__name__, ", ".join(["%s=%r" % i for i in zip(self._fields, self)]))


class _TypedDict(dict):
    def __init_subclass__(cls, total=True):
        pass


def TypeVar(name, *args, **kw):
    return _Hint(name)


def NewType(name, base):
    return lambda x: x


def cast(t, value):
    return value


def _same(f):
    return f


overload = final = no_type_check = override = _same


def runtime_checkable(cls):
    """isinstance(x, cls) looks whether x's class has the methods that cls names."""
    names = set()
    for c in cls.__mro__:
        if c not in (object, Protocol, Generic):
            names.update([n for n in c.__dict__ if n not in _NOT_ASKED], c.__dict__.get("__annotations__", ()))

    def has(own, other):
        return own is cls and all([hasattr(other, n) for n in names])
    cls.__class_subclasscheck__ = classmethod(has)
    return cls


_NOT_ASKED = ("__module__", "__qualname__", "__name__", "__doc__", "__dict__", "__annotations__", "__slots__", "__init__", "__weakref__", "__abstractmethods__",
              "__class_subclasscheck__", "__class_getitem__", "__init_subclass__")


def get_type_hints(x):
    out = {}
    for c in reversed(getattr(x, "__mro__", (x,))):
        out.update(getattr(c, "__annotations__", {}))
    return out


def NamedTuple(name, fields):
    return type(name, (_NamedTuple,), {"__annotations__": dict(fields), "__module__": "__main__"})


def TypedDict(name, fields, *, total=True):
    return type(name, (_TypedDict,), {"__annotations__": dict(fields), "__module__": "__main__"})


NamedTuple.__mro_entries__ = lambda bases: (_NamedTuple,)
TypedDict.__mro_entries__ = lambda bases: (_TypedDict,)


def get_origin(x):
    return None


def get_args(x):
    return ()


def assert_never(x):
    raise AssertionError("Expected code to be unreachable, but got: %r" % (x,))


def assert_type(value, t):
    return value


def reveal_type(value):
    return value


def dataclass_transform(**kw):
    return _same


ParamSpec = TypeVarTuple = TypeAliasType = TypeVar

# These are real classes, also for isinstance() and to derive from
List, Dict, Set, FrozenSet, Tuple, Type, Text = list, dict, set, frozenset, tuple, type, str
_COLLECTIONS = {"DefaultDict": "defaultdict", "OrderedDict": "OrderedDict", "Counter": "Counter", "Deque": "deque", "ChainMap": "ChainMap"}
_ABC = {n: n for n in ("Hashable Iterable Iterator Reversible Generator Sized Container Collection Callable Awaitable Coroutine AsyncIterable AsyncIterator AsyncGenerator "
                       "Sequence MutableSequence MutableSet Mapping MutableMapping MappingView KeysView ItemsView ValuesView ByteString").split()}
_ABC["AbstractSet"] = "Set"


class _IO:
    def __class_getitem__(cls, item):
        return cls


IO = TextIO = BinaryIO = _IO


class SupportsInt(Protocol):
    pass


SupportsFloat = SupportsIndex = SupportsAbs = SupportsRound = SupportsBytes = SupportsComplex = SupportsInt


def __getattr__(name):
    if name in _ABC:
        import collections.abc
        found = getattr(collections.abc, _ABC[name])
    elif name in _COLLECTIONS:
        import collections
        found = getattr(collections, _COLLECTIONS[name])
    elif name in ("Match", "Pattern"):
        import re
        found = getattr(re, name)
    elif name.startswith("__"):
        raise AttributeError(name)
    else:
        found = _Hint(name)
    globals()[name] = found
    return found
