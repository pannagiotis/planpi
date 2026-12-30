"""Tools for working with functions, as in CPython."""
from collections import namedtuple

WRAPPER_ASSIGNMENTS = ("__module__", "__name__", "__qualname__", "__doc__", "__annotations__")
WRAPPER_UPDATES = ("__dict__",)
_missing = object()


def update_wrapper(wrapper, wrapped, assigned=WRAPPER_ASSIGNMENTS, updated=WRAPPER_UPDATES):
    for name in assigned:
        value = getattr(wrapped, name, _missing)
        if value is not _missing:
            try:
                setattr(wrapper, name, value)
            except AttributeError:
                pass
    for name in updated:
        for k, v in getattr(wrapped, name, {}).items():
            try:
                setattr(wrapper, k, v)
            except AttributeError:
                pass
    try:
        wrapper.__wrapped__ = wrapped
    except AttributeError:
        pass
    return wrapper


def wraps(wrapped, assigned=WRAPPER_ASSIGNMENTS, updated=WRAPPER_UPDATES):
    return lambda wrapper: update_wrapper(wrapper, wrapped, assigned, updated)


class partial:
    def __class_getitem__(cls, item):
        return cls

    def __init__(self, func, *args, **keywords):
        if not callable(func):
            raise TypeError("the first argument must be callable")
        if isinstance(func, partial):
            args = func.args + args
            keywords = func.keywords | keywords
            func = func.func
        self.func = func
        self.args = args
        self.keywords = keywords

    def __call__(self, *args, **keywords):
        return self.func(*self.args, *args, **(self.keywords | keywords))

    def __repr__(self):
        args = [repr(self.func)] + [repr(a) for a in self.args]
        args += ["%s=%r" % i for i in self.keywords.items()]
        return "functools.partial(" + ", ".join(args) + ")"


class partialmethod:
    def __class_getitem__(cls, item):
        return cls

    def __init__(self, func, *args, **keywords):
        self.func = func
        self.args = args
        self.keywords = keywords

    def __get__(self, obj, cls=None):
        func = self.func
        if obj is None:
            return partial(func, *self.args, **self.keywords)
        return partial(func, obj, *self.args, **self.keywords)


def reduce(function, iterable, initial=_missing):
    it = iter(iterable)
    if initial is _missing:
        try:
            initial = next(it)
        except StopIteration:
            raise TypeError("reduce() of empty iterable with no initial value") from None
    for element in it:
        initial = function(initial, element)
    return initial


CacheInfo = namedtuple("CacheInfo", "hits misses maxsize currsize")


def lru_cache(maxsize=128, typed=False):
    if callable(maxsize):
        return lru_cache(128, typed)(maxsize)
    if maxsize is not None and maxsize < 0:
        maxsize = 0

    def decorate(f):
        values = {}
        hits = misses = 0

        def cached(*args, **kwargs):
            nonlocal hits, misses
            key = (args, tuple(kwargs.items())) if kwargs else args
            if typed:
                key = (key, tuple([type(a) for a in args]))
            value = values.get(key, _missing)
            if value is not _missing:
                hits += 1
                if maxsize is not None:  # make it the most recent one
                    del values[key]
                    values[key] = value
                return value
            misses += 1
            value = f(*args, **kwargs)
            if maxsize != 0:
                if maxsize is not None and len(values) >= maxsize and key not in values:
                    del values[next(iter(values))]
                values[key] = value
            return value

        def cache_clear():
            nonlocal hits, misses
            values.clear()
            hits = misses = 0

        cached.cache_info = lambda: CacheInfo(hits, misses, maxsize, len(values))
        cached.cache_clear = cache_clear
        cached.cache_parameters = lambda: {"maxsize": maxsize, "typed": typed}
        return update_wrapper(cached, f)

    return decorate


def cache(f):
    return lru_cache(maxsize=None)(f)


def cmp_to_key(compare):
    class K:
        __slots__ = ("obj",)

        def __init__(self, obj):
            self.obj = obj

        def __lt__(self, other):
            return compare(self.obj, other.obj) < 0

        def __gt__(self, other):
            return compare(self.obj, other.obj) > 0

        def __eq__(self, other):
            return compare(self.obj, other.obj) == 0

        def __le__(self, other):
            return compare(self.obj, other.obj) <= 0

        def __ge__(self, other):
            return compare(self.obj, other.obj) >= 0

    return K


def total_ordering(cls):
    names = cls.__dict__
    if "__lt__" in names:
        rules = (("__gt__", lambda a, b: not (a < b or a == b)), ("__le__", lambda a, b: a < b or a == b), ("__ge__", lambda a, b: not a < b))
    elif "__gt__" in names:
        rules = (("__lt__", lambda a, b: not (a > b or a == b)), ("__ge__", lambda a, b: a > b or a == b), ("__le__", lambda a, b: not a > b))
    elif "__le__" in names:
        rules = (("__ge__", lambda a, b: not a <= b or a == b), ("__lt__", lambda a, b: a <= b and not a == b), ("__gt__", lambda a, b: not a <= b))
    elif "__ge__" in names:
        rules = (("__le__", lambda a, b: not a >= b or a == b), ("__gt__", lambda a, b: a >= b and not a == b), ("__lt__", lambda a, b: not a >= b))
    else:
        raise ValueError("must define at least one ordering operation: < > <= >=")
    for name, f in rules:
        if name not in names:
            setattr(cls, name, f)
    return cls


def singledispatch(func):
    registry = {object: func}

    def dispatch(cls):
        for c in cls.__mro__:
            if c in registry:
                return registry[c]
        return func

    def register(cls, f=None):
        if f is None:
            return lambda f: register(cls, f)
        for c in getattr(cls, "__args__", (cls,)):
            registry[c] = f
        return f

    def wrapper(*args, **kwargs):
        if not args:
            raise TypeError("%s requires at least 1 positional argument" % func.__name__)
        return dispatch(type(args[0]))(*args, **kwargs)

    update_wrapper(wrapper, func)
    wrapper.register = register
    wrapper.dispatch = dispatch
    wrapper.registry = registry
    return wrapper


class cached_property:
    def __class_getitem__(cls, item):
        return cls

    def __init__(self, func):
        self.func = func
        self.attrname = None
        self.__doc__ = func.__doc__

    def __set_name__(self, owner, name):
        self.attrname = name

    def __get__(self, obj, cls=None):
        if obj is None:
            return self
        values = obj.__dict__
        name = self.attrname
        value = values.get(name, _missing)
        if value is _missing:
            value = self.func(obj)
            setattr(obj, name, value)
        return value
