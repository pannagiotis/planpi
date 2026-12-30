"""What the commands in /bin have in common: options, reading files or a pipe, errors.

    from command import Command
    c = Command(__doc__, "in", "")          # options -i and -n
    for line in c.lines(c.names): ...
    c.end()
"""
import os
import sys

import planpi


class Command:
    """flags: letters of options without a value; values: letters of those with one."""

    def __init__(self, doc, flags="", values="", least=0, args=None):
        self.name = os.path.basename(sys.argv[0]).replace(".py", "")
        self.doc = doc.strip()
        self.names = []
        self.failed = False
        self._options = {}
        args = list(sys.argv[1:] if args is None else args)
        while args:
            a = args.pop(0)
            if a == "--help":
                print(self.doc)
                sys.exit()
            if a == "--":
                self.names += args
                break
            if len(a) < 2 or a[0] != "-":
                self.names.append(a)
                continue
            if a[1:].isdigit() and "n" in values:       # head -5
                self._options["n"] = a[1:]
                continue
            for i, letter in enumerate(a[1:]):
                if letter in flags:
                    self._options[letter] = True
                elif letter in values:
                    rest = a[i + 2:] or (args.pop(0) if args else self.usage())
                    self._options[letter] = rest
                    break
                else:
                    self.usage(f"unknown option -{letter}")
        if len(self.names) < least:
            self.usage()

    def __getattr__(self, name):
        """c.i is True if -i was given; for options with a value, the value or None."""
        if len(name) == 1:
            return self._options.get(name)
        raise AttributeError(name)

    def number(self, letter, default):
        value = self._options.get(letter)
        if value is None:
            return default
        try:
            return int(value)
        except ValueError:
            self.usage(f"-{letter} needs a number")

    def usage(self, message=None):
        if message:
            print(f"{self.name}: {message}", file=sys.stderr)
        print(self.doc, file=sys.stderr)
        sys.exit(2)

    def error(self, message):
        print(f"{self.name}: {message}", file=sys.stderr)
        self.failed = True

    def explain(self, name, e):
        reasons = {2: "no such file or folder", 13: "not allowed without the administrator (sudo)", 17: "exists already", 20: "not a folder",
                   21: "is a folder", 28: "no room", 39: "the folder is not empty"}
        if e.errno in (5, 13, 110, 121) and planpi.is_far(name):
            reasons = {5: "its computer can't be reached", 13: "not allowed there, or the folder is only to read (see far -w)", 110: "its computer doesn't answer",
                       121: "its computer refused; maybe its disk is full"}
        self.error(f"{name}: {reasons.get(e.errno, e)}")

    def end(self):
        sys.exit(1 if self.failed else 0)

    # ---- input ----
    def open(self, name):
        """The file as bytes to read from ("-": standard input), or None after an error."""
        if name == "-":
            return sys.stdin.buffer
        try:
            if os.path.isdir(name):
                raise OSError(21)
            return open(name, "rb")
        except OSError as e:
            self.explain(name, e)
            return None

    def inputs(self, names):
        """(name, open file) for each name, or for standard input if there are none."""
        for name in names or ["-"]:
            f = self.open(name)
            if f:
                yield name, f

    def lines(self, names):
        """The lines of all files, as text, without the line breaks."""
        for _, f in self.inputs(names):
            yield from text_lines(f)


def pieces(f):
    """The contents in pieces of bytes. A pipe or the keyboard gives what it has."""
    read = f.read1 if f is sys.stdin.buffer else f.read
    while True:
        data = read(32768)
        if not data:
            return
        yield data


def text_lines(f):
    rest = b""
    for piece in pieces(f):
        parts = (rest + piece).split(b"\n")
        rest = parts.pop()
        for line in parts:
            yield line.decode("utf-8", "replace")
    if rest:
        yield rest.decode("utf-8", "replace")


def copy_file(source, target):
    with open(source, "rb") as a, open(target, "wb") as b:
        while True:
            data = a.read(65536)
            if not data:
                return
            b.write(data)


def copy_tree(source, target):
    """Copies a file, or a folder with everything in it (into an existing folder, too)."""
    if os.path.isdir(source):
        if not os.path.isdir(target):
            os.mkdir(target)
        for name in os.listdir(source):
            copy_tree(f"{source}/{name}", f"{target}/{name}")
    else:
        copy_file(source, target)


def move_tree(source, target):
    """Renames it; between this computer and another one, copies it and then removes it."""
    try:
        os.rename(source, target)
        return
    except OSError as e:
        if e.errno != 18:
            raise
    if os.path.exists(target) and (os.path.isdir(target) or os.path.isdir(source)):
        raise OSError(17)
    copy_tree(source, target)                   # if that fails, all is still where it was
    if os.path.isdir(source):
        import shutil
        shutil.rmtree(source)
    else:
        os.remove(source)


def inside(path, folder):
    """Whether path is the folder itself or somewhere in it."""
    path, folder = os.path.abspath(path), os.path.abspath(folder)
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def destination(source, target):
    """Where source goes: into target if that is a folder."""
    return os.path.join(target, os.path.basename(os.path.abspath(source))) if os.path.isdir(target) else target


def size_text(n):
    for unit in "B", "KB", "MB":
        if n < 1024 or unit == "MB":
            return f"{n} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def folder_size(path):
    if not os.path.isdir(path):
        return os.stat(path).st_size
    return sum(folder_size(f"{path}/{name}") for name in os.listdir(path))
