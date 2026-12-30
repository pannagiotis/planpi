"""Data classes, as in CPython except that slots= is ignored."""


class _Missing:
    def __repr__(self):
        return "MISSING"


MISSING = _Missing()


class KW_ONLY:
    pass


class FrozenInstanceError(AttributeError):
    pass


class InitVar:
    def __init__(self, type):
        self.type = type

    def __class_getitem__(cls, type):
        return InitVar(type)


class Field:
    def __init__(self, default, default_factory, init, repr, hash, compare, metadata, kw_only):
        self.name = self.type = None
        self.default = default
        self.default_factory = default_factory
        self.init = init
        self.repr = repr
        self.hash = hash
        self.compare = compare
        self.metadata = metadata or {}
        self.kw_only = kw_only
        self._kind = "field"

    def __repr__(self):
        return "Field(name=%r,type=%r,default=%r,default_factory=%r,init=%r,repr=%r,hash=%r,compare=%r,metadata=%r,kw_only=%r)" % (
            self.name, self.type, self.default, self.default_factory, self.init, self.repr, self.hash,
            self.compare, self.metadata, self.kw_only)


def field(*, default=MISSING, default_factory=MISSING, init=True, repr=True, hash=None, compare=True, metadata=None, kw_only=MISSING):
    if default is not MISSING and default_factory is not MISSING:
        raise ValueError("cannot specify both default and default_factory")
    return Field(default, default_factory, init, repr, hash, compare, metadata, kw_only)


def _function(name, args, body, env):
    code = "def %s(%s):\n %s\n" % (name, ", ".join(args), "\n ".join(body or ["pass"]))
    exec(code, env)
    return env[name]


def _tuple_of(who, fields):
    return "(" + "".join(["%s.%s," % (who, f.name) for f in fields]) + ")"


def dataclass(cls=None, /, *, init=True, repr=True, eq=True, order=False, unsafe_hash=False, frozen=False,
              match_args=True, kw_only=False, slots=False, weakref_slot=False):
    if cls is None:
        return lambda cls: dataclass(cls, init=init, repr=repr, eq=eq, order=order, unsafe_hash=unsafe_hash,
                                     frozen=frozen, match_args=match_args, kw_only=kw_only)
    if order and not eq:
        raise ValueError("eq must be true if order is true")
    fields = {}
    for base in reversed(cls.__mro__[1:]):
        fields.update(getattr(base, "__dataclass_fields__", {}))
        if getattr(base, "_dataclass_frozen_", False) and "_dataclass_frozen_" in base.__dict__ and not frozen:
            raise TypeError("cannot inherit non-frozen dataclass from a frozen one")
    body = cls.__dict__
    annotations = body.get("__annotations__", {})
    only_kw = kw_only
    for name, kind in annotations.items():
        if kind is KW_ONLY:
            only_kw = True
            continue
        value = body.get(name, MISSING)
        f = value if isinstance(value, Field) else field(default=value)
        f.name = name
        f.type = kind
        if getattr(kind, "_name", None) == "ClassVar":
            f._kind = "class"
        elif isinstance(kind, InitVar) or kind is InitVar:
            f._kind = "init"
        if f.kw_only is MISSING:
            f.kw_only = only_kw
        if f._kind != "class" and isinstance(f.default, (list, dict, set)):
            raise ValueError("mutable default %r for field %s is not allowed: use default_factory" % (type(f.default), name))
        if isinstance(value, Field):
            if f.default is MISSING:
                delattr(cls, name)
            else:
                setattr(cls, name, f.default)
        fields[name] = f
    for name, value in body.items():
        if isinstance(value, Field) and name not in annotations:
            raise TypeError("%r is a field but has no type annotation" % name)
    cls.__dataclass_fields__ = fields
    cls._dataclass_frozen_ = frozen
    all = [f for f in fields.values() if f._kind != "class"]
    real = [f for f in all if f._kind == "field"]
    given = [f for f in all if f.init]
    env = {"_MISSING": MISSING, "_factory": _Missing(), "_set": object.__setattr__, "__name__": cls.__module__}

    if init and "__init__" not in body:
        args = ["self"]
        code = []
        seen = None
        for f in [f for f in given if not f.kw_only] + [None] + [f for f in given if f.kw_only]:
            if f is None:
                if any([f.kw_only for f in given]):
                    args.append("*")
                continue
            if f.default is not MISSING:
                env["_d_" + f.name] = f.default
                args.append("%s=_d_%s" % (f.name, f.name))
            elif f.default_factory is not MISSING:
                args.append("%s=_factory" % f.name)
            else:
                if seen and not f.kw_only:
                    raise TypeError("non-default argument %r follows default argument %r" % (f.name, seen))
                args.append(f.name)
                continue
            if not f.kw_only:
                seen = f.name
        for f in real:
            value = f.name
            if f.default_factory is not MISSING:
                env["_f_" + f.name] = f.default_factory
                value = "_f_%s()" % f.name
                if f.init:
                    value += " if %s is _factory else %s" % (f.name, f.name)
            elif not f.init:
                if f.default is MISSING:
                    continue
                env["_d_" + f.name] = f.default
                value = "_d_" + f.name
            code.append("_set(self, %r, %s)" % (f.name, value) if frozen else "self.%s = %s" % (f.name, value))
        if hasattr(cls, "__post_init__"):
            code.append("self.__post_init__(%s)" % ", ".join([f.name for f in given if f._kind == "init"]))
        cls.__init__ = _function("__init__", args, code, env)

    if repr and "__repr__" not in body:
        shown = [f.name for f in real if f.repr]
        running = []

        def __repr__(self):
            if id(self) in running:
                return "..."
            running.append(id(self))
            try:
                return "%s(%s)" % (type(self).__qualname__, ", ".join(["%s=%r" % (n, getattr(self, n)) for n in shown]))
            finally:
                running.pop()
        cls.__repr__ = __repr__

    compared = [f for f in real if f.compare]
    mine, theirs = _tuple_of("self", compared), _tuple_of("other", compared)
    same = "if type(other) is not type(self): return NotImplemented"
    if eq and "__eq__" not in body:
        cls.__eq__ = _function("__eq__", ["self", "other"], [same, "return %s == %s" % (mine, theirs)], env)
    if order:
        for name, op in (("__lt__", "<"), ("__le__", "<="), ("__gt__", ">"), ("__ge__", ">=")):
            if name in body:
                raise TypeError("Cannot overwrite attribute %s in class %s" % (name, cls.__name__))
            setattr(cls, name, _function(name, ["self", "other"], [same, "return %s %s %s" % (mine, op, theirs)], env))
    if unsafe_hash or (eq and frozen and "__hash__" not in body):
        hashed = [f for f in real if (f.compare if f.hash is None else f.hash)]
        cls.__hash__ = _function("__hash__", ["self"], ["return hash(%s)" % _tuple_of("self", hashed)], env)
    elif eq and "__hash__" not in body:
        def __hash__(self):
            raise TypeError("unhashable type: '%s'" % type(self).__name__)
        cls.__hash__ = __hash__
    if frozen:
        def __setattr__(self, name, value):
            raise FrozenInstanceError("cannot assign to field %r" % name)

        def __delattr__(self, name):
            raise FrozenInstanceError("cannot delete field %r" % name)
        cls.__setattr__ = __setattr__
        cls.__delattr__ = __delattr__
    if match_args and "__match_args__" not in body:
        cls.__match_args__ = tuple([f.name for f in given if not f.kw_only])
    return cls


def fields(obj):
    try:
        found = obj.__dataclass_fields__
    except AttributeError:
        raise TypeError("must be called with a dataclass type or instance") from None
    return tuple([f for f in found.values() if f._kind == "field"])


def is_dataclass(obj):
    return hasattr(obj, "__dataclass_fields__")


def _convert(x, whole):
    if is_dataclass(x) and not isinstance(x, type):
        return whole(x)
    if isinstance(x, tuple) and hasattr(x, "_fields"):
        return type(x)(*[_convert(i, whole) for i in x])
    if isinstance(x, (list, tuple)):
        return type(x)([_convert(i, whole) for i in x])
    if isinstance(x, dict):
        return {_convert(k, whole): _convert(v, whole) for k, v in x.items()}
    from copy import deepcopy
    return deepcopy(x)


def asdict(obj, *, dict_factory=dict):
    if isinstance(obj, type) or not is_dataclass(obj):
        raise TypeError("asdict() should be called on dataclass instances")

    def whole(o):
        return dict_factory([(f.name, _convert(getattr(o, f.name), whole)) for f in fields(o)])
    return whole(obj)


def astuple(obj, *, tuple_factory=tuple):
    if isinstance(obj, type) or not is_dataclass(obj):
        raise TypeError("astuple() should be called on dataclass instances")

    def whole(o):
        return tuple_factory([_convert(getattr(o, f.name), whole) for f in fields(o)])
    return whole(obj)


def replace(obj, /, **changes):
    if isinstance(obj, type) or not is_dataclass(obj):
        raise TypeError("replace() should be called on dataclass instances")
    for f in obj.__dataclass_fields__.values():
        if f._kind == "class":
            continue
        if not f.init:
            if f.name in changes:
                raise TypeError("field %s is declared with init=False, it cannot be specified with replace()" % f.name)
        elif f.name not in changes:
            if f._kind == "init" and f.default is MISSING:
                raise TypeError("InitVar %r must be specified with replace()" % f.name)
            changes[f.name] = getattr(obj, f.name)
    return type(obj)(**changes)


def make_dataclass(cls_name, fields, *, bases=(), namespace=None, **kw):
    body = dict(namespace or {})
    annotations = {}
    for f in fields:
        if isinstance(f, str):
            annotations[f] = "typing.Any"
        else:
            annotations[f[0]] = f[1]
            if len(f) == 3:
                body[f[0]] = f[2]
    body["__annotations__"] = annotations
    return dataclass(type(cls_name, bases, body), **kw)
