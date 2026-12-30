"""Copies of objects: copy(x) with the same things in it, deepcopy(x) with copies of those, too."""
import types


class Error(Exception):
    pass


error = Error
_SAME = (type(None), int, float, bool, complex, str, bytes, type, range, type(...), type(NotImplemented), types.FunctionType, types.BuiltinFunctionType,
         types.MethodType, types.ModuleType, type((lambda x: lambda: x)(1)), property, frozenset)
_BUILT_IN = (list, dict, set, tuple, bytearray, frozenset, str, bytes, int, float)


def _state(x):
    getstate = getattr(x, "__getstate__", None)
    if getstate and hasattr(x, "__setstate__"):
        return getstate()
    return getattr(x, "__dict__", None)


def _set_state(y, state):
    if hasattr(y, "__setstate__"):
        y.__setstate__(state)
    elif state:
        y.__dict__.update(state)


def _rebuild(x, made, memo):
    """From what __reduce_ex__ gave."""
    if isinstance(made, str):
        return x
    deep = memo is not None
    make, args, state, items, pairs = (tuple(made) + (None, None, None))[:5]
    y = make(*(deepcopy(args, memo) if deep else args))
    if deep:
        memo[id(x)] = y
    if state is not None:
        _set_state(y, deepcopy(state, memo) if deep else state)
    for i in items or ():
        y.append(deepcopy(i, memo) if deep else i)
    for k, v in pairs or ():
        y[deepcopy(k, memo) if deep else k] = deepcopy(v, memo) if deep else v
    return y


def _own_reduce(cls):
    for c in cls.__mro__:
        if c is not object and ("__reduce_ex__" in c.__dict__ or "__reduce__" in c.__dict__):
            return "__reduce_ex__" if "__reduce_ex__" in c.__dict__ else "__reduce__"


def _instance(x, cls, memo):
    """An object of a class written in Python."""
    how = _own_reduce(cls)
    if how:
        return _rebuild(x, x.__reduce_ex__(4) if how == "__reduce_ex__" else x.__reduce__(), memo)
    deep = memo is not None
    base = next((b for b in _BUILT_IN if issubclass(cls, b)), None)
    if base in (tuple, str, bytes, int, float, frozenset):
        y = base.__new__(cls, base([deepcopy(i, memo) for i in x]) if deep and base in (tuple, frozenset) else x)
    elif issubclass(cls, BaseException):
        y = cls.__new__(cls, *x.args)
    else:
        y = base.__new__(cls) if base else cls.__new__(cls)
    if deep:
        memo[id(x)] = y
    if base is dict:
        for k, v in dict.items(x):
            dict.__setitem__(y, deepcopy(k, memo) if deep else k, deepcopy(v, memo) if deep else v)
    elif base is list:
        list.extend(y, [deepcopy(i, memo) if deep else i for i in list.__iter__(x)])
    elif base is set:
        set.update(y, x)
    elif base is bytearray:
        bytearray.extend(y, x)
    state = _state(x)
    if state is not None and state is not getattr(y, "__dict__", None):
        _set_state(y, deepcopy(state, memo) if deep else state)
    return y


def _registered(cls):
    import sys
    table = sys.modules.get("copyreg")
    return table and table.dispatch_table.get(cls)


def copy(x):
    cls = type(x)
    if cls in _SAME or cls is tuple:
        return x
    if cls in (list, dict, set, bytearray):
        return x[:] if cls is bytearray else x.copy()
    if hasattr(cls, "__copy__"):
        return x.__copy__()
    reduce = _registered(cls)
    if reduce:
        return _rebuild(x, reduce(x), None)
    if isinstance(x, _SAME) and not hasattr(x, "__dict__"):
        return x
    if isinstance(x, tuple):                        # named
        return x
    if isinstance(x, BaseException):
        return _instance(x, cls, None)
    if hasattr(x, "copy") and not hasattr(x, "__dict__"):
        return x.copy()
    if not hasattr(x, "__dict__"):
        try:
            return cls(x)                           # array and the like
        except TypeError:
            raise Error("un(shallow)copyable object of type %s" % cls)
    return _instance(x, cls, None)


def deepcopy(x, memo=None):
    cls = type(x)
    if cls in _SAME and cls is not frozenset:
        return x
    if memo is None:
        memo = {}
    known = memo.get(id(x))
    if known is not None:
        return known
    if cls is list:
        y = memo[id(x)] = []
        for i in x:
            y.append(deepcopy(i, memo))
    elif cls is dict:
        y = memo[id(x)] = {}
        for k, v in x.items():
            y[deepcopy(k, memo)] = deepcopy(v, memo)
    elif cls is tuple:
        y = tuple([deepcopy(i, memo) for i in x])
        if id(x) in memo:                           # it is in itself, by way of a list
            return memo[id(x)]
        if all([a is b for a, b in zip(x, y)]):
            y = x
    elif cls in (set, frozenset):
        y = cls([deepcopy(i, memo) for i in x])
    elif cls is bytearray:
        y = x[:]
    elif hasattr(cls, "__deepcopy__"):
        y = x.__deepcopy__(memo)
    else:
        reduce = _registered(cls)
        if reduce:
            y = _rebuild(x, reduce(x), memo)
        elif hasattr(cls, "_fields") and isinstance(x, tuple):
            y = cls(*[deepcopy(i, memo) for i in x])
        elif not hasattr(x, "__dict__"):
            y = copy(x)
        else:
            y = _instance(x, cls, memo)
    memo[id(x)] = y
    memo.setdefault(id(memo), []).append(x)         # so that nothing else gets its id
    return y
