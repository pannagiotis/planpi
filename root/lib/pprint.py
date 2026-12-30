"""Prints nested lists, dictionaries and so on, one item per line when they are long."""




def _sorted(items, key=None):
    items = list(items)
    try:
        return sorted(items, key=key)
    except TypeError:
        return sorted(items, key=lambda i: str(type(key(i) if key else i)) + repr(key(i) if key else i))


class PrettyPrinter:
    def __init__(self, indent=1, width=80, depth=None, stream=None, *, compact=False, sort_dicts=True, underscore_numbers=False):
        self.indent = indent
        self.width = width
        self.depth = depth
        self.stream = stream
        self.compact = compact
        self.sort_dicts = sort_dicts
        self.underscore_numbers = underscore_numbers

    def _repr(self, x, level=0):
        """Everything on one line."""
        if self.depth and level >= self.depth and isinstance(x, (dict, list, tuple, set)) and x:
            return "{...}" if isinstance(x, (dict, set)) else "[...]" if isinstance(x, list) else "(...)"
        t = type(x)
        if t is dict:
            items = _sorted(x.items(), key=lambda i: i[0]) if self.sort_dicts else x.items()
            return "{" + ", ".join([self._repr(k, level + 1) + ": " + self._repr(v, level + 1) for k, v in items]) + "}"
        if t is list:
            return "[" + ", ".join([self._repr(i, level + 1) for i in x]) + "]"
        if t is tuple:
            return "(" + ", ".join([self._repr(i, level + 1) for i in x]) + (",)" if len(x) == 1 else ")")
        if t is set and x:
            return "{" + ", ".join([self._repr(i, level + 1) for i in _sorted(x)]) + "}"
        if t is int and self.underscore_numbers:
            return "{:_d}".format(x)
        return repr(x)

    def _format(self, x, out, column, after, level):
        text = self._repr(x, level)
        t = type(x)
        if len(text) <= self.width - column - after or not x or t not in (dict, list, tuple, set) or (self.depth and level >= self.depth):
            out.append(text)
            return
        pad = " " * (self.indent - 1)
        inner = column + self.indent
        if t is dict:
            out.append("{" + pad)
            items = _sorted(x.items(), key=lambda i: i[0]) if self.sort_dicts else list(x.items())
            for n, (k, v) in enumerate(items):
                key = self._repr(k, level + 1)
                if n:
                    out.append(",\n" + " " * inner)
                out.append(key + ": ")
                self._format(v, out, inner + len(key) + 2, after + 1 if n == len(items) - 1 else 1, level + 1)
            out.append("}")
            return
        opening, closing = ("[", "]") if t is list else ("(", ",)" if len(x) == 1 else ")") if t is tuple else ("{", "}")
        out.append(opening + pad)
        items = _sorted(x) if t is set else x
        after += len(closing)
        newline = ",\n" + " " * inner
        between = ""
        width = most = self.width - inner + 1
        for n, i in enumerate(items):
            last = n == len(items) - 1
            if last:
                most -= after
                width -= after
            if self.compact:
                text = self._repr(i, level + 1)
                need = len(text) + 2
                if width < need:
                    width = most
                    if between:
                        between = newline
                if width >= need:
                    width -= need
                    out.append(between + text)
                    between = ", "
                    continue
            out.append(between)
            between = newline
            self._format(i, out, inner, after if last else 1, level + 1)
        out.append(closing)

    def pformat(self, x):
        out = []
        self._format(x, out, 0, 0, 0)
        return "".join(out)

    def pprint(self, x):
        print(self.pformat(x), file=self.stream)


def pformat(object, indent=1, width=80, depth=None, *, compact=False, sort_dicts=True, underscore_numbers=False):
    return PrettyPrinter(indent, width, depth, compact=compact, sort_dicts=sort_dicts, underscore_numbers=underscore_numbers).pformat(object)


def pprint(object, stream=None, indent=1, width=80, depth=None, *, compact=False, sort_dicts=True, underscore_numbers=False):
    print(pformat(object, indent, width, depth, compact=compact, sort_dicts=sort_dicts, underscore_numbers=underscore_numbers), file=stream)


def pp(object, *args, sort_dicts=False, **kw):
    pprint(object, *args, sort_dicts=sort_dicts, **kw)


def saferepr(object):
    return PrettyPrinter()._repr(object)
