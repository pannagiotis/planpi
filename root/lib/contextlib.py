# Plan Π: contextlib, without the async variants.
class _GeneratorManager:
    def __init__(self, gen):
        self.gen = gen

    def __call__(self, f):  # as a decorator
        from functools import wraps

        @wraps(f)
        def inner(*args, **kw):
            with self._again():
                return f(*args, **kw)
        return inner

    def __enter__(self):
        return next(self.gen)

    def __exit__(self, kind, value, tb):
        if kind is None:
            try:
                next(self.gen)
            except StopIteration:
                return False
            raise RuntimeError("generator didn't stop")
        if value is None:
            value = kind()
        try:
            self.gen.throw(value)
        except StopIteration as e:
            return e is not value
        except BaseException as e:
            if e is value:
                return False
            raise
        raise RuntimeError("generator didn't stop after throw()")


class AbstractContextManager:
    def __class_getitem__(cls, item):
        return cls

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None


class AbstractAsyncContextManager:
    def __class_getitem__(cls, item):
        return cls


def contextmanager(f):
    from functools import wraps

    @wraps(f)
    def helper(*args, **kw):
        manager = _GeneratorManager(f(*args, **kw))
        manager._again = lambda: _GeneratorManager(f(*args, **kw))
        return manager
    return helper


class ContextDecorator:
    def __call__(self, f):
        def inner(*args, **kw):
            with self:
                return f(*args, **kw)
        return inner


class closing:
    def __init__(self, thing):
        self.thing = thing

    def __enter__(self):
        return self.thing

    def __exit__(self, *exc):
        self.thing.close()


class suppress:
    def __init__(self, *kinds):
        self.kinds = kinds

    def __enter__(self):
        pass

    def __exit__(self, kind, value, tb):
        return kind is not None and issubclass(kind, self.kinds)


class ExitStack:
    """Several context managers and functions, left in reverse."""

    def __init__(self):
        self._exits = []

    def enter_context(self, manager):
        value = manager.__enter__()
        self._exits.append(manager.__exit__)
        return value

    def push(self, manager):
        self._exits.append(manager.__exit__ if hasattr(manager, "__exit__") else manager)
        return manager

    def callback(self, f, *args, **kw):
        self._exits.append(lambda kind, value, tb: f(*args, **kw) and False)
        return f

    def pop_all(self):
        new = type(self)()
        new._exits, self._exits = self._exits, []
        return new

    def __enter__(self):
        return self

    def __exit__(self, kind, value, tb):
        first, changed = value, False
        while self._exits:
            try:
                if self._exits.pop()(kind, value, tb) and kind is not None:
                    kind = value = tb = None
            except BaseException as e:
                kind, value, tb, changed = type(e), e, None, True
        if value is not None and value is not first and changed:
            raise value
        return first is not None and value is None

    def close(self):
        self.__exit__(None, None, None)


class nullcontext:
    def __init__(self, enter_result=None):
        self.enter_result = enter_result

    def __enter__(self):
        return self.enter_result

    def __exit__(self, *exc):
        pass


class _Redirect:
    def __init__(self, target):
        self._target = target
        self._old = []

    def __enter__(self):
        import sys
        self._old.append(getattr(sys, self._stream))
        setattr(sys, self._stream, self._target)
        return self._target

    def __exit__(self, *exc):
        import sys
        setattr(sys, self._stream, self._old.pop())


class redirect_stdout(_Redirect):
    _stream = "stdout"


class redirect_stderr(_Redirect):
    _stream = "stderr"


class chdir:
    def __init__(self, path):
        self.path = path
        self._old = []

    def __enter__(self):
        import os
        self._old.append(os.getcwd())
        os.chdir(self.path)

    def __exit__(self, *exc):
        import os
        os.chdir(self._old.pop())
