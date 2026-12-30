"""Messages about what a program does, for its author: getLogger(name).info("text %s", value)"""
import io
import sys
import time

CRITICAL = FATAL = 50
ERROR = 40
WARNING = WARN = 30
INFO = 20
DEBUG = 10
NOTSET = 0
BASIC_FORMAT = "%(levelname)s:%(name)s:%(message)s"
raiseExceptions = True

_names = {CRITICAL: "CRITICAL", ERROR: "ERROR", WARNING: "WARNING", INFO: "INFO", DEBUG: "DEBUG", NOTSET: "NOTSET"}
_disabled = 0


def getLevelName(level):
    if isinstance(level, str):
        for number, name in _names.items():
            if name == level:
                return number
    return _names.get(level, "Level %s" % level)


def getLevelNamesMapping():
    return {name: number for number, name in _names.items()}


def addLevelName(level, name):
    _names[level] = name


def _level(level):
    if isinstance(level, str):
        number = getLevelName(level)
        if not isinstance(number, int):
            raise ValueError("Unknown level: %r" % level)
        return number
    return level


class LogRecord:
    def __init__(self, name, level, pathname, lineno, msg, args, exc_info, func=None, sinfo=None, **kw):
        if len(args) == 1 and isinstance(args[0], dict) and args[0]:
            args = args[0]
        self.name, self.msg, self.args, self.exc_info, self.exc_text = name, msg, args, exc_info, None
        self.levelno, self.levelname = level, getLevelName(level)
        self.pathname, self.lineno, self.funcName, self.stack_info = pathname, lineno, func, sinfo
        self.filename = pathname.rsplit("/", 1)[-1]
        self.module = self.filename.rsplit(".", 1)[0]
        self.created = time.time()
        self.msecs = int(self.created % 1 * 1000)
        self.process, self.processName, self.thread, self.threadName = __import__("os").getpid(), "MainProcess", 1, "MainThread"
        self.relativeCreated = (self.created - _start) * 1000

    def getMessage(self):
        text = str(self.msg)
        return text % self.args if self.args else text


_start = time.time()


def makeLogRecord(values):
    record = LogRecord(None, None, "", 0, "", (), None)
    for name, value in values.items():
        setattr(record, name, value)
    return record


class Formatter:
    converter = time.localtime
    default_time_format = "%Y-%m-%d %H:%M:%S"
    default_msec_format = "%s,%03d"

    def __init__(self, fmt=None, datefmt=None, style="%", validate=True, *, defaults=None):
        self._style, self.datefmt, self._defaults = style, datefmt, defaults or {}
        self._fmt = fmt or {"%": "%(message)s", "{": "{message}", "$": "${message}"}[style]

    def usesTime(self):
        return "asctime" in self._fmt

    def formatTime(self, record, datefmt=None):
        when = time.localtime(record.created)
        if datefmt:
            return time.strftime(datefmt, when)
        return self.default_msec_format % (time.strftime(self.default_time_format, when), record.msecs)

    def formatException(self, exc_info):
        out = io.StringIO()
        sys.print_exception(exc_info[1], out)
        return out.getvalue().rstrip("\n")

    def formatMessage(self, record):
        values = dict(self._defaults)
        values.update(record.__dict__)
        if self._style == "{":
            return self._fmt.format(**values)
        if self._style == "$":
            from string import Template
            return Template(self._fmt).substitute(values)
        return self._fmt % values

    def format(self, record):
        record.message = record.getMessage()
        if self.usesTime():
            record.asctime = self.formatTime(record, self.datefmt)
        text = self.formatMessage(record)
        if record.exc_info and not record.exc_text:
            record.exc_text = self.formatException(record.exc_info)
        return text + "\n" + record.exc_text if record.exc_text else text


class Filter:
    def __init__(self, name=""):
        self.name = name

    def filter(self, record):
        return not self.name or record.name == self.name or record.name.startswith(self.name + ".")


class Filterer:
    def __init__(self):
        self.filters = []

    def addFilter(self, f):
        if f not in self.filters:
            self.filters.append(f)

    def removeFilter(self, f):
        if f in self.filters:
            self.filters.remove(f)

    def filter(self, record):
        for f in self.filters:
            if not (f.filter(record) if hasattr(f, "filter") else f(record)):
                return False
        return True


_handlers = []


class Handler(Filterer):
    def __init__(self, level=NOTSET):
        super().__init__()
        self.level, self.formatter, self.name, self.lock = _level(level), None, None, None
        _handlers.append(self)

    def setLevel(self, level):
        self.level = _level(level)

    def setFormatter(self, formatter):
        self.formatter = formatter

    def get_name(self):
        return self.name

    def set_name(self, name):
        self.name = name

    def format(self, record):
        return (self.formatter or _plain).format(record)

    def handle(self, record):
        if self.filter(record):
            self.emit(record)
            return True
        return False

    def emit(self, record):
        raise NotImplementedError("emit must be implemented by Handler subclasses")

    def handleError(self, record):
        if raiseExceptions:
            sys.stderr.write("--- Logging error ---\n")
            sys.print_exception(sys.exc_info()[1], sys.stderr)

    def createLock(self):
        pass

    acquire = release = flush = createLock

    def close(self):
        if self in _handlers:
            _handlers.remove(self)


class NullHandler(Handler):
    def handle(self, record):
        pass

    emit = handle


class StreamHandler(Handler):
    terminator = "\n"

    def __init__(self, stream=None):
        super().__init__()
        self.stream = sys.stderr if stream is None else stream

    def setStream(self, stream):
        before, self.stream = self.stream, stream
        return before

    def flush(self):
        if hasattr(self.stream, "flush"):
            try:
                self.stream.flush()
            except ValueError:                      # closed
                pass

    def emit(self, record):
        try:
            self.stream.write(self.format(record) + self.terminator)
        except Exception:
            self.handleError(record)


class FileHandler(StreamHandler):
    def __init__(self, filename, mode="a", encoding=None, delay=False, errors=None):
        self.baseFilename = filename
        super().__init__(open(filename, mode))

    def close(self):
        self.stream.close()
        super().close()


class _LastResort(StreamHandler):
    def emit(self, record):
        self.stream = sys.stderr
        super().emit(record)


_plain = Formatter()
lastResort = _LastResort()
lastResort.level = WARNING
_handlers.clear()


class Logger(Filterer):
    def __init__(self, name, level=NOTSET):
        super().__init__()
        self.name, self.level, self.handlers = name, _level(level), []
        self.parent, self.propagate, self.disabled = None, True, False
        self.manager = manager

    def setLevel(self, level):
        self.level = _level(level)

    def getEffectiveLevel(self):
        logger = self
        while logger:
            if logger.level:
                return logger.level
            logger = logger.parent
        return NOTSET

    def isEnabledFor(self, level):
        return not self.disabled and level > _disabled and level >= self.getEffectiveLevel()

    def getChild(self, suffix):
        return getLogger(suffix if self is root else self.name + "." + suffix)

    def addHandler(self, handler):
        if handler not in self.handlers:
            self.handlers.append(handler)

    def removeHandler(self, handler):
        if handler in self.handlers:
            self.handlers.remove(handler)

    def hasHandlers(self):
        logger = self
        while logger:
            if logger.handlers:
                return True
            logger = logger.parent if logger.propagate else None
        return False

    def makeRecord(self, name, level, fn, lno, msg, args, exc_info, func=None, extra=None, sinfo=None):
        record = LogRecord(name, level, fn, lno, msg, args, exc_info, func, sinfo)
        for key, value in (extra or {}).items():
            setattr(record, key, value)
        return record

    def handle(self, record):
        if self.disabled or not self.filter(record):
            return
        logger, found = self, False
        while logger:
            for h in logger.handlers:
                found = True
                if record.levelno >= h.level:
                    h.handle(record)
            logger = logger.parent if logger.propagate else None
        if not found and lastResort and record.levelno >= lastResort.level:
            lastResort.handle(record)

    def _log(self, level, msg, args, exc_info=None, extra=None, stack_info=False, stacklevel=1):
        if isinstance(exc_info, BaseException):
            exc_info = type(exc_info), exc_info, None
        elif exc_info and not isinstance(exc_info, tuple):
            exc_info = sys.exc_info()
        if exc_info and exc_info[1] is None:
            exc_info = None
        self.handle(self.makeRecord(self.name, level, "", 0, msg, args, exc_info, None, extra))

    def log(self, level, msg, *args, **kw):
        if self.isEnabledFor(level):
            self._log(level, msg, args, **kw)

    def debug(self, msg, *args, **kw):
        self.log(DEBUG, msg, *args, **kw)

    def info(self, msg, *args, **kw):
        self.log(INFO, msg, *args, **kw)

    def warning(self, msg, *args, **kw):
        self.log(WARNING, msg, *args, **kw)

    warn = warning

    def error(self, msg, *args, **kw):
        self.log(ERROR, msg, *args, **kw)

    def exception(self, msg, *args, exc_info=True, **kw):
        self.log(ERROR, msg, *args, exc_info=exc_info, **kw)

    def critical(self, msg, *args, **kw):
        self.log(CRITICAL, msg, *args, **kw)

    fatal = critical

    def __repr__(self):
        return "<%s %s (%s)>" % (type(self).__name__, self.name, getLevelName(self.getEffectiveLevel()))


class RootLogger(Logger):
    def __init__(self, level):
        super().__init__("root", level)


class Manager:
    disable = 0

    def __init__(self):
        self.loggerDict = {}

    def getLogger(self, name):
        return getLogger(name)


manager = Manager()
root = RootLogger(WARNING)
manager.root = Logger.root = root
_class = Logger


def getLoggerClass():
    return _class


def setLoggerClass(cls):
    global _class
    _class = cls


def getLogger(name=None):
    """The logger of that name; what "a.b" is told, "a" is told too."""
    if not name or name == "root":
        return root
    known = manager.loggerDict
    if name not in known:
        logger = known[name] = _class(name)
        up = name
        while "." in up:
            up = up.rsplit(".", 1)[0]
            if up in known:
                break
        logger.parent = known.get(up, root) if up != name else root
        for other, l in known.items():
            if other.startswith(name + ".") and len(l.parent.name if l.parent is not root else "") < len(name):
                l.parent = logger
    return known[name]


class LoggerAdapter:
    def __init__(self, logger, extra=None, merge_extra=False):
        self.logger, self.extra = logger, extra

    def process(self, msg, kwargs):
        kwargs["extra"] = self.extra
        return msg, kwargs

    def log(self, level, msg, *args, **kw):
        if self.logger.isEnabledFor(level):
            msg, kw = self.process(msg, kw)
            self.logger.log(level, msg, *args, **kw)

    debug, info, warning = Logger.debug, Logger.info, Logger.warning
    error, exception, critical = Logger.error, Logger.exception, Logger.critical

    def __getattr__(self, name):
        return getattr(self.logger, name)


def disable(level=CRITICAL):
    global _disabled
    _disabled = _level(level)


def basicConfig(*, filename=None, filemode="a", format=None, datefmt=None, style="%", level=None, stream=None, handlers=None, force=False, encoding=None, errors=None):
    if force:
        for h in list(root.handlers):
            root.removeHandler(h)
            h.close()
    if root.handlers:
        return
    if handlers is None:
        handlers = [FileHandler(filename, filemode) if filename else StreamHandler(stream)]
    formatter = Formatter(format or {"%": BASIC_FORMAT, "{": "{levelname}:{name}:{message}", "$": "${levelname}:${name}:${message}"}[style], datefmt, style)
    for h in handlers:
        if h.formatter is None:
            h.setFormatter(formatter)
        root.addHandler(h)
    if level is not None:
        root.setLevel(level)


def log(level, msg, *args, **kw):
    if not root.handlers:
        basicConfig()
    root.log(level, msg, *args, **kw)


def debug(msg, *args, **kw):
    log(DEBUG, msg, *args, **kw)


def info(msg, *args, **kw):
    log(INFO, msg, *args, **kw)


def warning(msg, *args, **kw):
    log(WARNING, msg, *args, **kw)


warn = warning


def error(msg, *args, **kw):
    log(ERROR, msg, *args, **kw)


def exception(msg, *args, exc_info=True, **kw):
    log(ERROR, msg, *args, exc_info=exc_info, **kw)


def critical(msg, *args, **kw):
    log(CRITICAL, msg, *args, **kw)


fatal = critical


def captureWarnings(capture):
    pass


def shutdown():
    for h in list(_handlers):
        h.close()
