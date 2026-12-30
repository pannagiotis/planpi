"""Abstract base classes. Plan Π has no metaclasses: ABCMeta is a function that
makes a class derived from ABC."""


def abstractmethod(f):
    f.__isabstractmethod__ = True
    return f


class ABC:
    __abstractmethods__ = frozenset()
    _abc_registry = ()

    def __new__(cls, *args, **kw):
        names = cls.__abstractmethods__
        if names:
            names = sorted(names)
            raise TypeError("Can't instantiate abstract class %s without an implementation for abstract method%s %s" % (
                cls.__name__, "s" if len(names) > 1 else "", ", ".join(["'%s'" % n for n in names])))
        return super().__new__(cls)

    def __init_subclass__(cls, **kw):
        super().__init_subclass__(**kw)
        cls._abc_registry = []
        names = set()
        for base in cls.__mro__:
            names.update(getattr(base, "__abstractmethods__", ()))
        names.update(cls.__dict__)
        cls.__abstractmethods__ = frozenset(
            [n for n in names if getattr(_find(cls, n), "__isabstractmethod__", False)])

    @classmethod
    def register(cls, subclass):
        """From now on, issubclass(subclass, cls)."""
        for c in cls.__mro__:                       # what is one of these is one of those above it, too
            if c is not ABC and c is not object and issubclass(c, ABC) and subclass not in c._abc_registry:
                c._abc_registry.append(subclass)
        return subclass

    @classmethod
    def __subclasshook__(cls, subclass):
        return NotImplemented

    def __class_subclasscheck__(cls, subclass):     # when it isn't derived from cls; for isinstance() too
        answer = cls.__subclasshook__(subclass)
        if answer is not NotImplemented:
            return answer
        for c in cls._abc_registry:
            if issubclass(subclass, c):
                return True
        return False


def _find(cls, name):
    for c in cls.__mro__:
        if c is not object and name in c.__dict__:
            return c.__dict__[name]


def ABCMeta(name, bases, namespace):
    if not any([issubclass(b, ABC) for b in bases]):
        bases = tuple([b for b in bases if b is not object]) + (ABC,)
    return type(name, bases, namespace)


def abstractproperty(f):
    return property(abstractmethod(f))


def update_abstractmethods(cls):
    return cls
