"""Values of a context. Without threads there is one context; copy_context().run() goes back to the old values afterwards."""
_values = {}
_missing = object()


class Token:
    MISSING = _missing

    def __init__(self, var, old):
        self.var, self.old_value = var, old


class ContextVar:
    def __init__(self, name, *, default=_missing):
        self.name, self._default = name, default

    def __class_getitem__(cls, item):
        return cls

    def get(self, default=_missing):
        value = _values.get(self, _missing)
        if value is _missing:
            value = self._default if default is _missing else default
            if value is _missing:
                raise LookupError(self)
        return value

    def set(self, value):
        token = Token(self, _values.get(self, _missing))
        _values[self] = value
        return token

    def reset(self, token):
        if token.var is not self:
            raise ValueError("the token was made by another ContextVar")
        if token.old_value is _missing:
            _values.pop(self, None)
        else:
            _values[self] = token.old_value


class Context:
    def __init__(self):
        self._values = {}

    def run(self, f, *args, **kw):
        global _values
        before, _values = _values, self._values
        try:
            return f(*args, **kw)
        finally:
            _values = before

    def copy(self):
        c = Context()
        c._values = dict(self._values)
        return c

    def __getitem__(self, var):
        return self._values[var]

    def __contains__(self, var):
        return var in self._values

    def get(self, var, default=None):
        return self._values.get(var, default)

    def __iter__(self):
        return iter(self._values)

    def __len__(self):
        return len(self._values)

    def items(self):
        return self._values.items()


def copy_context():
    c = Context()
    c._values = dict(_values)
    return c
