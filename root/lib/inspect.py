import sys

# Generator function.
_g = lambda: (yield)

# Closure type.
_ct = type((lambda x: (lambda: x))(None))

def getmembers(obj, pred=None):
    res = []
    for name in dir(obj):
        val = getattr(obj, name)
        if pred is None or pred(val):
            res.append((name, val))
    res.sort()
    return res


def isfunction(obj):
    return isinstance(obj, (type(isfunction), type(_g), _ct))


def isgeneratorfunction(obj):
    return isinstance(obj, type(_g))


def isgenerator(obj):
    return isinstance(obj, type((_g)()))


# In MicroPython there's currently no way to distinguish between generators and coroutines.
iscoroutinefunction = isgeneratorfunction
iscoroutine = isgenerator


class _Class:
    def meth():
        pass


_Instance = _Class()


def ismethod(obj):
    return isinstance(obj, type(_Instance.meth))


def isclass(obj):
    return isinstance(obj, type)


def ismodule(obj):
    return isinstance(obj, type(sys))


def getargspec(func):
    raise NotImplementedError("This is over-dynamic function, not supported by MicroPython")


def getmodule(obj, _filename=None):
    return None  # Not known


def getmro(cls):
    return cls.__mro__


def getsourcefile(obj):
    return None  # Not known


def getfile(obj):
    return "<unknown>"


def getsource(obj):
    return "<source redacted to save you memory>"


def currentframe():
    return None


def getframeinfo(frame, context=1):
    return ("<unknown>", -1, "<unknown>", [""], 0)


class _empty:
    pass


_POSITIONAL, _VAR_POSITIONAL, _KEYWORD, _VAR_KEYWORD = 1, 2, 3, 4


class Parameter:
    empty = _empty
    POSITIONAL_ONLY = 0
    POSITIONAL_OR_KEYWORD = _POSITIONAL
    VAR_POSITIONAL = _VAR_POSITIONAL
    KEYWORD_ONLY = _KEYWORD
    VAR_KEYWORD = _VAR_KEYWORD

    def __init__(self, name, kind, *, default=_empty, annotation=_empty):
        self.name = name
        self.kind = kind
        self.default = default
        self.annotation = annotation

    def __str__(self):
        s = {_VAR_POSITIONAL: "*", _VAR_KEYWORD: "**"}.get(self.kind, "") + self.name
        return s if self.default is _empty else s + "=" + repr(self.default)

    def __repr__(self):
        return '<Parameter "%s">' % self


class Signature:
    empty = _empty

    def __init__(self, parameters=None, *, return_annotation=_empty):
        self.parameters = {p.name: p for p in parameters or ()}
        self.return_annotation = return_annotation

    def __str__(self):
        out = []
        star = False
        for p in self.parameters.values():
            star = star or p.kind == _VAR_POSITIONAL
            if p.kind == _KEYWORD and not star:
                out.append("*")
                star = True
            out.append(str(p))
        return "(" + ", ".join(out) + ")"

    def __repr__(self):
        return "<Signature %s>" % self


def signature(f):
    """The arguments of a function written in Python. (Annotations of functions, and the
    names given to *args and **kwargs, aren't kept in Plan Π.)"""
    if not callable(f):
        raise TypeError("%r is not a callable object" % (f,))
    skip = 0
    if isclass(f):
        f = getattr(f, "__init__", None)
        skip = 1
    elif ismethod(f):
        f = f.__func__
        skip = 1
    elif not hasattr(f, "_signature_") and hasattr(type(f), "__call__"):
        f = type(f).__call__
        skip = 1
    while hasattr(f, "__wrapped__"):
        f = f.__wrapped__
    try:
        names, positional, flags, defaults, keyword_defaults = f._signature_
    except AttributeError:
        raise ValueError("no signature found for builtin %r" % (f,))
    out = []
    first = positional - len(defaults)
    for i in range(skip, positional):
        out.append(Parameter(names[i], _POSITIONAL, default=defaults[i - first] if i >= first else _empty))
    if flags & 4:
        out.append(Parameter("args", _VAR_POSITIONAL))
    for name in names[positional:]:
        out.append(Parameter(name, _KEYWORD, default=keyword_defaults.get(name, _empty)))
    if flags & 2:
        out.append(Parameter("kwargs", _VAR_KEYWORD))
    return Signature(out)
