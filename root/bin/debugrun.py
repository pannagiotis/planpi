"""debugrun FOLDER: runs a program for /apps/debugger.py, which gives it orders and shows where it is.

FOLDER is the debugger's window. In it are, each written in one step, as JSON:
start    {"file": the program, "arguments": text, "breaks": as below, "stop": at the first line?}
orders   a line for each: {"do": "go", "over", "in", "out", "pause", "until" with "line" and "file"}
         {"do": "breaks", "breaks": {file: {line: condition or ""}}}
         {"do": "look", "frame": 0 for the innermost, "open": [path, ...]}
         {"do": "evaluate", "frame": number, "text": what}
state    what is shown: {"number", "is": "running", "stopped" or "failed", "why", "stack": [[file, name, line], ...],
         "frame", "rows": [[depth, name, value, path, "" or "+" or "-"], ...], "answer": [number, text]}

The interpreter's part is src/python/moddebug.c."""
import json
import os
import re
import sys

import _debug
import planpi

EVERYWHERE = 1 << 28        # deeper than any function
MANY = 200                  # as many parts of a value are shown
SHORT = 100                 # characters of a value
PLAIN = (type(None), bool, int, float, complex)


def _generator():
    yield


CODE = (type, type(len), type(lambda: 0), type(_generator), type([].append), type(os))      # classes, functions, modules


# ---- values, without running any of the program's own code ----
def fields(value):
    """The attributes of an object of a class in Python, or None."""
    if is_code(value):
        return None
    try:
        found = value.__dict__
        return found if isinstance(found, dict) else None
    except AttributeError:
        return None


def is_code(value):
    return isinstance(value, CODE) or type(value).__name__ in ("function", "closure", "bound_method", "method")


def short(value, room=SHORT, deep=0):
    """A value in a few characters."""
    kind = type(value)
    if kind is int and not -(1 << 2000) < value < 1 << 2000:
        return "(an int of more than 600 digits)"
    if kind in PLAIN:
        return repr(value)
    if kind in (str, bytes, bytearray):
        text = repr(value[:room])
        return text + f"... ({len(value)})" if len(value) > room else text
    if kind in (list, tuple, set, frozenset, dict):
        start, end = {list: "[]", tuple: "()", set: "{}", dict: "{}"}.get(kind, ("frozenset({", "})"))
        if not value:
            return start + end if kind in (list, tuple, dict) else kind.__name__ + "()"
        if deep > 2:
            return start + "..." + end
        parts, used = [], 0
        for item in value.items() if kind is dict else value:
            if used > room:
                return start + ", ".join(parts) + f", ... ({len(value)})" + end
            part = short(item[0], room // 2, deep + 1) + ": " + short(item[1], room // 2, deep + 1) if kind is dict else short(item, room // 2, deep + 1)
            parts.append(part)
            used += len(part) + 2
        return start + ", ".join(parts) + ("," if kind is tuple and len(value) == 1 else "") + end
    if isinstance(value, type):
        return f"class {value.__name__}"
    if isinstance(value, type(os)):
        return f"module {value.__name__}"
    if is_code(value):
        return f"function {getattr(value, '__name__', '')}".rstrip()
    if isinstance(value, BaseException):
        return f"{kind.__name__}({', '.join(short(a, room // 2, deep + 1) for a in value.args)})"
    inside = fields(value)
    if inside is None:                          # made by the interpreter: its text is harmless
        text = repr(value)
        return text if len(text) <= room else text[:room] + "..."
    if isinstance(inside.get("_name_"), str):
        return f"{kind.__name__}.{inside['_name_']}"
    if deep > 1:
        return f"{kind.__name__}(...)" if inside else f"{kind.__name__}()"
    parts, used = [], 0
    for name, item in inside.items():
        if used > room:
            parts.append("...")
            break
        parts.append(f"{name}={short(item, room // 2, deep + 1)}")
        used += len(parts[-1]) + 2
    return f"{kind.__name__}({', '.join(parts)})"


def parts(value):
    """[(name, value)] of what is in a value, at most MANY."""
    out = []
    if isinstance(value, dict):
        for k in dict.keys(value):
            if len(out) >= MANY:
                break
            out.append((f"[{short(k, 40)}]", dict.get(value, k)))
    elif isinstance(value, (list, tuple)):
        base = list if isinstance(value, list) else tuple
        out = [(f"[{i}]", base.__getitem__(value, i)) for i in range(min(base.__len__(value), MANY))]
    elif isinstance(value, (set, frozenset)):
        for i, item in enumerate(value):
            if i >= MANY:
                break
            out.append((f"({i})", item))
    more = fields(value)
    if more:
        out += list(more.items())[:MANY]
    elif isinstance(value, BaseException):
        out.append((".args", value.args))
    return out


def size(value):
    try:
        return len(value) if isinstance(value, (dict, list, tuple, set, frozenset)) else 0
    except Exception:
        return 0


def has_parts(value):
    if type(value) in PLAIN or isinstance(value, (str, bytes)) or is_code(value):
        return False
    return bool(size(value) or fields(value) or isinstance(value, BaseException) and value.args)


class Runner:
    def __init__(self, folder):
        self.folder = folder
        self.orders = folder + "/orders"
        start = json.loads(planpi.take(folder + "/start"))
        self.path = start["file"]
        self.arguments = start["arguments"]
        self.breaks = {}                        # {file: {line: condition}}, where the user has set them
        self.known = {}                         # {file: {line: condition}}, moved to where a statement begins
        self.set_breaks(start["breaks"])
        self.stop = start["stop"]
        self.number = 0
        self.mode = "go"                        # or "in", "over", "out": what the program does since the last stop
        self.until = None
        self.trace = None                       # after an exception: the functions as they were
        self.frame, self.open = 0, set()
        self.answer = None
        self.asked = 0
        self.failed = None

    # ---- between the two programs ----
    def tell(self, what, why="", **more):
        self.number += 1
        state = {"number": self.number, "is": what, "why": why, "answer": self.answer}
        state.update(more)
        if not os.path.isdir(self.folder):
            planpi.kill(planpi.getpid())        # the window is gone
        planpi.replace(self.folder + "/state", None, json.dumps(state))

    def take(self):
        try:
            text = planpi.take(self.orders)
        except OSError:
            text = None
        return [json.loads(line) for line in (text or "").split("\n") if line]

    # ---- breakpoints ----
    def set_breaks(self, breaks):
        self.breaks = {file: {int(line): text for line, text in lines.items()} for file, lines in breaks.items()}
        self.known = {file: self.placed(file) for file in self.known}

    def placed(self, file):
        """The breakpoints of a file, each at the next line where a statement begins."""
        lines, out = _debug.lines(file) or {}, {}
        last = max(lines) if lines else 0
        for line, condition in self.breaks.get(file, {}).items():
            while line not in lines and line <= last:
                line += 1
            if line in lines:
                out[line] = condition
        return out

    def give_breaks(self):
        """To the interpreter, with the line to which it runs."""
        given = {file: dict(lines) for file, lines in self.known.items()}
        if self.until and self.until[0] in given:
            given[self.until[0]][self.until[1]] = ""
        _debug.breaks(given)

    def true(self, condition):
        if not condition:
            return True
        spaces = _debug.variables(0)
        try:
            return bool(eval(condition, spaces[1], spaces[0]))
        except Exception as e:                  # better to stop than to go past
            self.condition = f"the condition {condition}: {type(e).__name__}: {e}"
            return True

    # ---- the interpreter calls this ----
    def hook(self, why):
        if why == "file":                       # the first line of a file runs
            file = _debug.frame(0)[0]
            self.known[file] = {}
            self.known[file] = self.placed(file)
            if self.until and self.until[0] == file:
                self.move_until()
            self.give_breaks()
            return None
        if why == "look":
            limit = None
            for order in self.take():
                if order["do"] == "pause":
                    self.mode, self.limit = "pause", EVERYWHERE
                    limit = EVERYWHERE
                elif order["do"] == "breaks":
                    self.set_breaks(order["breaks"])
                    self.give_breaks()
            return limit
        file, name, line = _debug.frame(0)
        self.condition = ""
        if self.until == (file, line):
            why = "here"
        elif line in self.known.get(file, {}) and self.true(self.known[file][line]):
            why = self.condition or "a breakpoint"
        elif self.mode == "go" or _debug.depth() > self.limit:
            return None
        elif self.mode != "pause" and file.startswith("/lib/") and not self.library:
            return None                         # steps go past the system's modules, unless one began in them
        else:
            why = "paused" if self.mode == "pause" else ""
        flush()
        return self.wait(why)

    limit = EVERYWHERE
    library = False

    def move_until(self):
        file, line = self.until
        lines = _debug.lines(file) or {}
        while lines and line not in lines and line < max(lines):
            line += 1
        self.until = file, line

    def wait(self, why):
        """Stopped: does what the window orders, until the program goes on. Returns down to which depth it stops then."""
        self.frame = 0
        self.show(why)
        while True:
            seen = planpi.changes(self.folder)
            if not seen:
                planpi.kill(planpi.getpid())
            orders = self.take()
            for order in orders:
                do = order["do"]
                if do == "look":
                    self.frame, self.open = order["frame"], set(order["open"])
                    self.show(why)
                elif do == "evaluate":
                    self.frame = order["frame"]
                    self.evaluate(order["text"])
                    self.show(why)
                elif do == "breaks":
                    self.set_breaks(order["breaks"])
                    self.give_breaks()
                elif do in ("go", "over", "in", "out", "until"):
                    if self.trace:
                        return None
                    self.mode = "go" if do == "until" else do
                    self.until = (order["file"], order["line"]) if do == "until" else None
                    if self.until:
                        self.move_until()
                    self.give_breaks()
                    here = _debug.depth()
                    self.library = _debug.frame(0)[0].startswith("/lib/")
                    self.limit = {"in": EVERYWHERE, "over": here, "out": here - 1}.get(do, 0)
                    self.tell("running")
                    return self.limit
            if not orders:
                planpi.wait_change(self.folder, seen, 5)

    # ---- what the window shows ----
    def stack(self):
        if self.trace:
            return [list(place) for place, _, _ in self.trace]
        out = []
        while len(out) < 200 and (place := _debug.frame(len(out))):
            out.append(list(place))
        return out

    def spaces(self):
        """(locals, globals) of the function that the user looks at."""
        if self.trace:
            return self.trace[self.frame][1:]
        return _debug.variables(self.frame) or _debug.variables(0)

    def rows(self):
        out = []

        def add(deep, name, value, path):
            expands = has_parts(value)
            is_open = expands and path in self.open
            out.append([deep, name, short(value), path, "-" if is_open else "+" if expands else ""])
            if is_open and deep < 20 and len(out) < 2000:
                inside = parts(value)
                for name, item in inside:
                    add(deep + 1, name, item, path + "\n" + name)
                if size(value) > MANY:
                    out.append([deep + 1, "...", f"{size(value) - MANY} more", path + "\n...", ""])

        def group(title, items, path):
            if items:
                is_open = path in self.open
                out.append([0, title, "", path, "-" if is_open else "+"])
                if is_open:
                    for name, value in items:
                        add(1, name, value, path + "\n" + name)

        near, far = self.spaces()
        both = [(k, v) for k, v in near.items() if isinstance(k, str)]
        hidden = lambda name: name.startswith("__") and name.endswith("__")
        for name, value in both:
            if not is_code(value) and not hidden(name):
                add(0, name, value, name)
        if near is not far:
            wide = [(k, v) for k, v in far.items() if isinstance(k, str)]
            group("(functions in here)", [(k, v) for k, v in both if is_code(v) and not hidden(k)], "\nnear")
            group("(global)", [(k, v) for k, v in wide if not is_code(v) and not hidden(k)], "\nfar")
        else:
            wide = both
        group("(classes, functions, modules)", [(k, v) for k, v in wide if is_code(v) and not hidden(k)], "\ncode")
        return out

    def show(self, why):
        stack = self.stack()
        self.frame = max(0, min(self.frame, len(stack) - 1))
        try:
            rows = self.rows()
        except Exception as e:                  # a strange class: the rest still works
            rows = [[0, "(cannot be shown)", f"{type(e).__name__}: {e}", "\n", ""]]
        self.tell("failed" if self.trace else "stopped", why, stack=stack, frame=self.frame, rows=rows)

    def evaluate(self, text):
        """What the user has typed, in the function that is shown. Changes of its variables last."""
        near, far = self.spaces()
        space = near if near is far else dict(near)
        shown = ""
        try:
            try:
                code = compile(text, "<typed>", "eval")
            except SyntaxError:
                code = None
            if code:
                value = eval(code, far, space)
                shown = "" if value is None else repr(value)
            else:
                exec(compile(text, "<typed>", "exec"), far, space)
        except BaseException as e:
            shown = f"{type(e).__name__}: {e}"
        if self.trace and near is not far:
            near.update(space)
        elif near is not far:
            for name, value in space.items():
                if name in near and near[name] is value:
                    continue
                if _debug.set(self.frame, name, value):
                    continue
                if self.is_class():
                    near[name] = value
                elif not shown:
                    shown = f"({name} is not a variable of this function, and it can't get new ones)"
        flush()
        self.asked += 1
        self.answer = [self.asked, shown if len(shown) < 20000 else shown[:20000] + "..."]

    def is_class(self):
        """Whether what is shown is a class being made: then its variables are the real ones, else a copy each time."""
        return _debug.variables(self.frame)[0] is _debug.variables(self.frame)[0]

    # ---- from beginning to end ----
    def run(self):
        import shlex
        import types
        with open(self.path) as f:
            source = f.read()
        main = types.ModuleType("__main__")
        main.__file__ = self.path
        sys.modules["__main__"] = main
        try:
            sys.argv[:] = [self.path] + shlex.split(self.arguments)
        except ValueError as e:
            sys.exit(f"The arguments: {e}")
        sys.path[0] = os.path.dirname(self.path)
        if not self.path.startswith(("/bin/", "/apps/", "/lib/")) and "/home/python" not in sys.path:
            sys.path.append("/home/python")
        self.mode = "in" if self.stop else "go"
        self.limit = EVERYWHERE if self.stop else 0
        self.tell("running")
        _debug.start(self.hook, self.limit)
        try:
            exec(compile(source, self.path, "exec"), main.__dict__)
        except SystemExit:
            raise
        except BaseException as e:
            _debug.off()
            flush()
            self.fail(e)
            sys.exit(1)
        finally:
            _debug.off()

    def fail(self, e):
        """Nobody has caught an exception: shows it like Python, and keeps everything to look at."""
        import traceback
        text = "".join(line for line in traceback.format_exception(e) if '"/bin/debugrun.py"' not in line)
        sys.stderr.write(text)
        found, trace = _debug.trace()
        why = f"{type(e).__name__}: {e}"
        self.trace = list(trace) if found is e else []
        places = re.findall(r'File "([^"]*)", line (\d+)', text)
        if isinstance(e, SyntaxError) and places or not self.trace:         # in a file that didn't begin to run
            file, line = places[-1] if places else (self.path, 1)
            self.trace.insert(0, ((file, "", int(line)), {}, {}))
        self.wait(why)


def flush():
    try:
        sys.stdout.flush()
    except Exception:
        pass


if __name__ == "__main__":
    if len(sys.argv) != 2 or not os.path.exists(sys.argv[1] + "/start"):
        sys.exit(print(__doc__))
    Runner(sys.argv[1]).run()
