"""Warnings go to the error output, each once for the same text."""
import sys

filters = []
_seen = set()
_catching = []


class WarningMessage:
    def __init__(self, message, category, filename="", lineno=0, file=None, line=None):
        self.message, self.category, self.filename, self.lineno = message, category, filename, lineno


def formatwarning(message, category, filename="", lineno=0, line=None):
    return "%s: %s\n" % (category.__name__, message)


def showwarning(message, category, filename="", lineno=0, file=None, line=None):
    (file or sys.stderr).write(formatwarning(message, category, filename, lineno))


def _action(category, text):
    for action, message, kind in filters:
        if issubclass(category, kind) and (not message or __import__("re").match(message, text)):
            return action
    return "ignore" if issubclass(category, (DeprecationWarning, PendingDeprecationWarning, ImportWarning)) else "default"


def warn(message, category=None, stacklevel=1, source=None, **kw):
    if isinstance(message, Warning):
        category, text = type(message), str(message)
    else:
        category, text = category or UserWarning, message
        message = category(text)
    action = _action(category, text)
    if action == "error":
        raise message
    if action == "ignore":
        return
    if action != "always":
        if (text, category) in _seen:
            return
        _seen.add((text, category))
    if _catching and _catching[-1] is not None:
        _catching[-1].append(WarningMessage(message, category))
    else:
        showwarning(message, category)


def warn_explicit(message, category, filename="", lineno=0, *args, **kw):
    warn(message, category)


def filterwarnings(action, message="", category=Warning, module="", lineno=0, append=False):
    filters.insert(len(filters) if append else 0, (action, message, category))


def simplefilter(action, category=Warning, lineno=0, append=False):
    filterwarnings(action, "", category, append=append)


def resetwarnings():
    filters.clear()


class catch_warnings:
    def __init__(self, *, record=False, module=None, action=None, category=Warning, **kw):
        self._record, self._action, self._category = record, action, category

    def __enter__(self):
        global _seen
        self._before = list(filters), _seen
        _seen = set()
        _catching.append([] if self._record else None)
        if self._action:
            simplefilter(self._action, self._category)
        return _catching[-1]

    def __exit__(self, *exc):
        global _seen
        _catching.pop()
        filters[:], _seen = self._before


def deprecated(message, *, category=DeprecationWarning, stacklevel=1):
    def same(f):
        return f
    return same
