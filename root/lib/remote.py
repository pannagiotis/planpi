"""Copying files from and to other computers, for scp and sftp.

These two are ordinary programs, with the rights of whoever starts them, and see neither keys nor what the server sends:
/bin/far.py has the connection, and is limited. It gives them a folder in /far that no other program can use, with all of the
server's files in it."""
import os
import posixpath
import re
import sys
import time

import planpi
from command import inside, size_text

NOTES = "/home/ssh/far"
PIECE = 131072
REASONS = {2: "no such file or folder", 4: "stopped", 5: "the connection is lost", 13: "not allowed", 17: "exists already", 20: "is not a folder", 21: "is a folder",
           22: "the name is too long, or not possible", 27: "it is too large", 28: "there is no room", 39: "the folder is not empty", 110: "the server doesn't answer",
           121: "the server refused; maybe its disk is full"}
remotes = []


class Stop(Exception):
    """There is no connection; the user knows why."""


class Remote:
    def __init__(self, tool, user, host, port=None, key=None):
        self.who = user, host, port
        name = f"{tool}-{os.getpid()}" + (f"-{len(remotes) + 1}" if remotes else "")
        self.root, self.note, self.host = "/far/" + name, f"{NOTES}/{name}", host
        # far goes on in the background when it is connected; until then it has the keyboard, for its questions
        planpi.run("/bin/far.py", "--for", f"{tool}:{os.getpid()}", "-w", *(["-p", str(port)] if port else []), *(["-i", key] if key else []), f"{user}@{host}:/", name)
        if not os.path.isdir(self.root):
            raise Stop
        remotes.append(self)
        try:
            with open(self.note) as f:
                self.home = f.read().split("\n")[1]
        except (OSError, IndexError):
            raise Stop

    def path(self, name, folder=None):
        """The name here for a path there; one that doesn't begin with / is in folder, or your home there."""
        if name == "~" or name.startswith("~/"):
            name, folder = name[2:], None
        there = posixpath.normpath(posixpath.join("/", folder or self.home, name))
        return self.root + ("/" + there.lstrip("/")).rstrip("/")

    def there(self, path):
        return path[len(self.root):] or "/"


def end():
    """To be called whatever happens: far ends when its note is gone (or, a second later, when this program is)."""
    for r in remotes:
        try:
            os.remove(r.note)
        except OSError:
            pass
    remotes.clear()


def shown(path):
    for r in remotes:
        if path == r.root or path.startswith(r.root + "/"):
            return f"{r.host}:{r.there(path)}"
    return path


def fitting(path):
    """The paths that a name with * ? or [ ] at its end stands for; or only itself."""
    from fnmatch import fnmatch
    folder, _, last = path.rpartition("/")
    if not re.search(r"[*?\[]", last) or os.path.exists(path):
        return [path]
    names = sorted(n for n in os.listdir(folder or "/") if fnmatch(n, last) and (n[0] != "." or last[0] == "."))
    return [folder + "/" + n for n in names]


class Copier:
    def __init__(self, tool, recursive=False, quiet=False):
        self.tool, self.recursive, self.quiet = tool, recursive, quiet
        self.failed = False

    def error(self, text):
        self.failed = True
        print(f"{self.tool}: {text}", file=sys.stderr)

    def explain(self, path, e):
        self.error(f"{shown(path)}: {REASONS.get(e.errno, e)}")

    def into(self, sources, target):
        """Copies all of these: into target if that is a folder, else as target."""
        folder = os.path.isdir(target)
        if len(sources) > 1 and not folder:
            self.error(f"{shown(target)}: is not a folder")
            return
        for source in sources:
            last = os.path.basename(source)
            if any(source == r.root for r in remotes):
                last = ""                       # all of the server: its folder has no name
            self.copy(source, os.path.join(target, last).rstrip("/") if folder else target)

    def copy(self, source, target, top=True):
        try:
            if not os.path.exists(source):
                os.stat(source)                 # says why
            if not os.path.isdir(source):
                if os.path.isdir(target):
                    raise OSError(21, target)
                if source == target:
                    self.error(f"{shown(source)}: that is the same file")
                    return
                self.file(source, target)
                return
        except OSError as e:
            self.explain(target if e.errno == 21 else source, e)
            return
        if not self.recursive:
            self.error(f"{shown(source)}: is a folder; -r copies all that is in it")
        elif top and inside(target, source):
            self.error(f"{shown(source)}: cannot copy it into itself")
        else:
            self.folder(source, target)

    def folder(self, source, target):
        try:
            names = sorted(os.listdir(source))
            left_out = planpi.far_about(source)[1]
        except OSError as e:
            self.explain(source, e)
            return
        try:
            if not os.path.isdir(target):
                os.mkdir(target)
        except OSError as e:
            self.explain(target, e)
            return
        if left_out:
            self.error(f"{shown(source)}: {left_out} not copied: links to nothing, devices, or names that can't be used here")
        for name in names:
            path = f"{source}/{name}"
            if os.path.isdir(path) and os.path.islink(path):        # it could lead anywhere, also back
                self.error(f"{shown(path)}: not copied, it is a link to a folder")
            else:
                self.copy(path, f"{target}/{name}", False)

    def file(self, source, target):
        size, done, start, said = os.stat(source).st_size, 0, time.ticks_ms(), 0
        name = os.path.basename(source)
        tell = not self.quiet and sys.stdout.isatty()
        with open(source, "rb") as a:
            try:
                with open(target, "wb") as b:
                    while True:
                        try:
                            data = a.read(PIECE)
                        except OSError as e:
                            self.explain(source, e)
                            self.error(f"{shown(target)}: only a part of it is there")
                            return
                        if not data:
                            break
                        b.write(data)
                        done += len(data)
                        took = time.ticks_diff(time.ticks_ms(), start)
                        if tell and took - said > 500 and done < size:
                            said = took
                            print(f"\r{name[:40]:<40} {done * 100 // size:>3}%  {size_text(done):>9}  {size_text(done * 1000 // took)}/s   ", end="")
            except OSError as e:
                if said:
                    print()
                self.explain(target, e)
                return
        if tell:
            took = max(time.ticks_diff(time.ticks_ms(), start), 1)
            print(f"\r{name[:40]:<40} 100%  {size_text(done):>9}  {size_text(done * 1000 // took)}/s   ")
