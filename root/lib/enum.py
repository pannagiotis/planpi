"""Enumerations. Plan Π has no metaclasses: Enum prepares its subclasses in
__init_subclass__, and the interpreter's __class_*__ hooks stand for the
operators on the classes themselves."""


class _Later:
    """An operator on values that are not known yet, as in RW = R | W."""

    def __init__(self, a, op, b):
        self.a = a
        self.op = op
        self.b = b

    def __or__(self, other):
        return _Later(self, "|", other)

    def __and__(self, other):
        return _Later(self, "&", other)

    def __xor__(self, other):
        return _Later(self, "^", other)

    __ror__ = __or__
    __rand__ = __and__
    __rxor__ = __xor__

    def __invert__(self):
        return _Later(self, "~", None)

    @property
    def value(self):
        a = self.a.value if isinstance(self.a, _Later) else self.a
        b = self.b.value if isinstance(self.b, _Later) else self.b
        return a | b if self.op == "|" else a & b if self.op == "&" else a ^ b if self.op == "^" else ~a


class auto(_Later):
    value = None

    def __init__(self, value=None):
        self.value = value


class member:
    def __init__(self, value):
        self.value = value


class nonmember:
    def __init__(self, value):
        self.value = value


def _is_plain(value):
    # Functions, properties and the like stay as they are.
    if isinstance(value, (property, staticmethod, classmethod, nonmember)):
        return False
    if isinstance(value, (_Later, member)):
        return True
    return not (hasattr(value, "__get__") or (callable(value) and not isinstance(value, Enum if "Enum" in globals() else type)))


class Enum:
    _member_map_ = {}
    _data_ = None

    def __init_subclass__(cls, *, boundary=None, **kw):
        super().__init_subclass__(**kw)
        for base in cls.__mro__[1:]:
            if base._member_map_ if issubclass(base, Enum) else False:
                raise TypeError("<enum %r> cannot extend <enum %r>" % (cls.__name__, base.__name__))
        for data in (int, str, float, tuple, bytes):
            if issubclass(cls, data):
                cls._data_ = data
        body = dict(cls.__dict__)
        if cls._data_:  # methods of Enum come before those of int or str
            for name in ("__repr__", "__str__", "__format__"):
                for base in cls.__mro__:
                    if name in base.__dict__ and (issubclass(base, Enum) or base is _Number):
                        setattr(cls, name, base.__dict__[name])
                        break
        ignore = body.get("_ignore_", ())
        if isinstance(ignore, str):
            ignore = ignore.replace(",", " ").split()
        names = [n for n, v in body.items()
                 if not (n.startswith("_") and n.endswith("_")) and n not in ignore and _is_plain(v)]
        for name in ignore:
            if name in body:
                delattr(cls, name)
        for name, value in body.items():
            if isinstance(value, nonmember):
                setattr(cls, name, value.value)
        cls._member_map_ = members = {}
        cls.__members__ = members
        cls._value2member_map_ = by_value = {}
        cls._others_ = others = []
        if not names:
            return
        new = cls.__dict__.get("__new__")
        init = body.get("__init__")
        if init is None:
            for base in cls.__mro__[1:]:
                if base is not Enum and issubclass(base, Enum) and "_init_" in base.__dict__:
                    init = base._init_
        values = []
        for name in names:
            value = body[name]
            if isinstance(value, member):
                value = value.value
            if isinstance(value, auto):
                if value.value is None:
                    value.value = cls._generate_next_value_(name, 1, len(values), values[:])
                value = value.value
            elif isinstance(value, _Later):
                value = value.value
            elif isinstance(value, tuple) and any([isinstance(v, auto) for v in value]):
                value = tuple([cls._generate_next_value_(name, 1, len(values), values[:]) if isinstance(v, auto) else v for v in value])
            values.append(value)
            args = value if isinstance(value, tuple) else (value,)
            if new is not None:
                item = new.__func__(cls, *args) if hasattr(new, "__func__") else new(cls, *args)
                if not hasattr(item, "_value_"):
                    item._value_ = value
            elif cls._data_ is not None:
                item = cls._data_.__new__(cls, *(args if cls._data_ is not tuple else (value,)))
                item._value_ = value if len(args) == 1 or cls._data_ is tuple else cls._data_(*args)
            else:
                item = object.__new__(cls)
                item._value_ = value
            if init is not None:
                init(item, *args)
            value = item._value_
            for other in members.values():
                if other._value_ == value and type(other._value_) is type(value):
                    item = other
                    break
            else:
                item._name_ = name
                item._sort_order_ = len(members)
                try:
                    by_value[value] = item
                except TypeError:
                    others.append(item)
            members[name] = item
            setattr(cls, name, item)
        if "__init__" in body:
            cls._init_ = init
            delattr(cls, "__init__")
        cls.__new__ = _lookup

    def __new__(cls, value=None, names=None, **kw):
        if names is None:
            return _lookup(cls, value)
        # Enum("Name", "A B C")
        if isinstance(names, str):
            names = names.replace(",", " ").split()
        if hasattr(names, "items"):
            names = names.items()
        body = {}
        start = kw.get("start", 1)
        for i, n in enumerate(names):
            if isinstance(n, str):
                body[n] = auto() if "start" not in kw else i + start
            else:
                body[n[0]] = n[1]
        body["__module__"] = kw.get("module", "__main__")
        return type(value, (cls,), body)

    def __init__(self, *args, **kw):
        pass

    @staticmethod
    def _generate_next_value_(name, start, count, last_values):
        numbers = [v for v in last_values if isinstance(v, int)]
        return max(numbers) + 1 if numbers else start

    @classmethod
    def _missing_(cls, value):
        return None

    @property
    def name(self):
        return self._name_

    @property
    def value(self):
        return self._value_

    def __repr__(self):
        return "<%s.%s: %r>" % (type(self).__name__, self._name_, self._value_)

    def __str__(self):
        return "%s.%s" % (type(self).__name__, self._name_)

    def __format__(self, spec):
        return format(str(self), spec)

    def __hash__(self):
        return hash(self._name_)

    def __eq__(self, other):
        return self is other

    def __reduce_ex__(self, protocol):
        return type(self), (self._value_,)

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self

    def __class_iter__(cls):
        return iter([m for n, m in cls._member_map_.items() if m._name_ == n])

    def __class_len__(cls):
        return sum([m._name_ == n for n, m in cls._member_map_.items()])

    def __class_getitem__(cls, name):
        return cls._member_map_[name]

    def __class_contains__(cls, value):
        if isinstance(value, cls):
            return True
        return any([m._value_ == value for m in cls._member_map_.values()])


def _lookup(cls, value=None, *rest):
    if type(value) is cls:
        return value
    if rest:
        value = (value,) + rest
    try:
        return cls._value2member_map_[value]
    except KeyError:
        pass
    except TypeError:
        for m in cls._others_:
            if m._value_ == value:
                return m
    if not cls._member_map_:
        raise TypeError("<enum %r> has no members; specify `names=()` if you meant to create a new, empty, enum" % cls.__name__)
    found = cls._missing_(value)
    if found is None:
        raise ValueError("%r is not a valid %s" % (value, cls.__qualname__))
    return found


class ReprEnum(Enum):
    pass


class _Number:
    # Comparisons and formatting as the plain value.
    def __str__(self):
        return str(self._value_)

    def __format__(self, spec):
        return format(self._value_, spec)

    def __hash__(self):
        return hash(self._value_)

    def __eq__(self, other):
        return self._value_ == (other._value_ if isinstance(other, Enum) else other)


class IntEnum(_Number, int, ReprEnum):
    pass


class StrEnum(_Number, str, ReprEnum):
    @staticmethod
    def _generate_next_value_(name, start, count, last_values):
        return name.lower()


class Flag(Enum):
    @staticmethod
    def _generate_next_value_(name, start, count, last_values):
        return 1 << max([v.bit_length() for v in last_values]) if last_values else start

    @classmethod
    def _missing_(cls, value):
        if not isinstance(value, int):
            return None
        mask = 0
        for m in cls._member_map_.values():
            mask |= m._value_
        if value < 0:
            value = mask & value
            if value in cls._value2member_map_:
                return cls._value2member_map_[value]
        elif value & ~mask and not issubclass(cls, int):
            raise ValueError("%r invalid value %d" % (cls, value))
        item = int.__new__(cls, value) if issubclass(cls, int) else object.__new__(cls)
        item._value_ = value
        names = [m._name_ for m in cls if m._value_ & value]
        rest = value & ~mask
        item._name_ = "|".join(names + ([str(rest)] if rest and names else [])) or None
        cls._value2member_map_[value] = item
        return item

    def _other(self, other):
        if isinstance(other, type(self)):
            return other._value_
        if isinstance(self, int) and isinstance(other, int):
            return other
        return None

    def __or__(self, other):
        other = self._other(other)
        return NotImplemented if other is None else type(self)(self._value_ | other)

    def __and__(self, other):
        other = self._other(other)
        return NotImplemented if other is None else type(self)(self._value_ & other)

    def __xor__(self, other):
        other = self._other(other)
        return NotImplemented if other is None else type(self)(self._value_ ^ other)

    __ror__ = __or__
    __rand__ = __and__
    __rxor__ = __xor__

    def __invert__(self):
        return type(self)(~self._value_)

    def __bool__(self):
        return bool(self._value_)

    def __contains__(self, other):
        return other._value_ & self._value_ == other._value_

    def __iter__(self):
        return iter([m for m in type(self) if m._value_ & self._value_])

    def __len__(self):
        return self._value_.bit_count()

    def __str__(self):
        return "%s.%s" % (type(self).__name__, self._name_) if self._name_ else "%s(%r)" % (type(self).__name__, self._value_)

    def __repr__(self):
        return "<%s.%s: %r>" % (type(self).__name__, self._name_, self._value_) if self._name_ else "<%s: %r>" % (type(self).__name__, self._value_)

    def __class_iter__(cls):
        return iter([m for n, m in cls._member_map_.items() if m._name_ == n and m._value_.bit_count() == 1])


class IntFlag(_Number, int, Flag):
    __repr__ = Flag.__repr__
    __or__ = __ror__ = Flag.__or__
    __and__ = __rand__ = Flag.__and__
    __xor__ = __rxor__ = Flag.__xor__
    __invert__ = Flag.__invert__


def unique(cls):
    twice = ["%s -> %s" % (n, m._name_) for n, m in cls.__members__.items() if n != m._name_]
    if twice:
        raise ValueError("duplicate values found in %r: %s" % (cls, ", ".join(twice)))
    return cls


EnumMeta = EnumType = Enum
