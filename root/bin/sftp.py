"""sftp [-P PORT] [-i KEY] [-b FILE] user@server[:path]
Looks around on another computer, and copies files from and to it. With the path of a file, only gets that.

  -P PORT   another port than 22
  -i KEY    only this key of those in /home/ssh/keys
  -b FILE   the commands are in this file; the first that fails ends it, except with a - in front of it

help shows the commands."""
import os
import re
import shlex
import sys
import time

import planpi
from command import Command, size_text
from remote import Copier, Remote, Stop, end, fitting, shown

HELP = """\
ls [-l] [-a] [names]         what is there; -l: with sizes and times
cd [folder], pwd             another folder there; which it is
get [-r] file [name]         copies a file from there; -r: a folder with all that is in it
mget [-r] files              several
put [-r] file [name]         copies a file to there
mput [-r] files              several
mkdir, rmdir folder          makes a folder there; removes an empty one
rm files                     deletes there, for good
rename old new               another name or folder there
lls, lcd, lpwd, lmkdir       the same as ls, cd, pwd, mkdir, but here
exit                         or bye, quit, Ctrl-D

In names, * stands for any characters and ? for one. Names with spaces: "in quotes"."""
FEWEST = {"get": 1, "mget": 1, "put": 1, "mput": 1, "mkdir": 1, "rmdir": 1, "rm": 1, "rename": 2, "lmkdir": 1}
MOST = {"cd": 1, "lcd": 1, "get": 2, "put": 2, "rename": 2, "pwd": 0, "lpwd": 0, "mkdir": 1, "rmdir": 1, "lmkdir": 1}
FLAGS = {"ls": "la", "lls": "la", "get": "r", "mget": "r", "put": "r", "mput": "r"}

c = Command(__doc__, "", "Pib", least=1)
if c.P and not (c.P.isdigit() and 0 < int(c.P) < 65536):
    c.usage("the port is a number from 1 to 65535")
m = re.match(r"(?:([^@\s:/]+)@)?([^@:\s/]+)(?::(.*))?$", c.names[0])
if len(c.names) > 1 or not m or not m[1] or m[2].startswith("-"):
    c.usage("where to? Like this: sftp ann@server")


class Session:
    def __init__(self, remote):
        self.remote, self.folder = remote, remote.home

    def there(self, name):
        return self.remote.path(name, self.folder)

    def several(self, names, here=False):
        """The paths for these names; an error for those that fit nothing."""
        out = []
        for name in names:
            path = os.path.abspath(name) if here else self.there(name)
            try:
                found = fitting(path)
            except OSError as e:
                self.copier.explain(path.rpartition("/")[0], e)
                continue
            if not found:
                self.copier.error(f"{name}: nothing fits")
            out += found
        return out

    def list(self, paths, flags):
        for path in paths:
            try:
                items = [(n, f"{path.rstrip('/')}/{n}") for n in sorted(os.listdir(path)) if n[0] != "." or "a" in flags] if os.path.isdir(path) and len(paths) == 1 else [(os.path.basename(path), path)]
                for name, full in items:
                    s = os.stat(full)
                    folder = s.st_mode & 0x4000
                    link = "l" in flags and planpi.far_about(full)[0]
                    line = name + "/" * bool(folder) + (" (link)" if link else "")
                    if "l" in flags:
                        when = time.localtime(s.st_mtime)
                        line = f"{'folder' if folder else size_text(s.st_size):>10}  {when[0]}-{when[1]:02}-{when[2]:02} {when[3]:02}:{when[4]:02}  {line}"
                    print(line)
            except OSError as e:
                self.copier.explain(path, e)

    def do(self, line):
        """One command. Returns whether it worked."""
        self.copier = Copier("sftp")
        try:
            word, *args = shlex.split(line)
        except ValueError as e:
            self.copier.error(e)
            return False
        flags = ""
        while word in FLAGS and args and args[0][0:1] == "-" and args[0] != "-":
            a = args.pop(0)
            if a == "--":
                break
            if set(a[1:]) - set(FLAGS[word]):
                self.copier.error(f"{word}: unknown option {a}")
                return False
            flags += a[1:]
        if len(args) < FEWEST.get(word, 0) or len(args) > MOST.get(word, 1000):
            self.copier.error("use it like this: " + next(h for h in HELP.split("\n") if re.search(rf"\b{word}\b", h.partition("  ")[0])))
            return False
        at = None                               # what an error is about
        try:
            self.copier.recursive = "r" in flags
            if word in ("help", "?"):
                print(HELP)
            elif word == "pwd":
                print(self.folder)
            elif word == "lpwd":
                print(os.getcwd())
            elif word == "ls":
                self.list(self.several(args or ["."]), flags)
            elif word == "lls":
                self.list(self.several(args or ["."], True), flags)
            elif word == "cd":
                at = self.there(args[0] if args else "~")
                if not os.path.isdir(at):
                    os.stat(at)
                    raise OSError(20)
                os.listdir(at)                  # or it can't be read
                self.folder = self.remote.there(at)
            elif word == "lcd":
                at = os.path.abspath(args[0] if args else "/home")
                os.chdir(at)
            elif word in ("get", "put") and len(args) == 2:
                to = os.path.abspath(args[1]) if word == "get" else self.there(args[1])
                self.go(self.several(args[:1], word == "put"), to)
            elif word in ("get", "mget"):
                self.go(self.several(args), os.getcwd())
            elif word in ("put", "mput"):
                self.go(self.several(args, True), self.there("."))
            elif word == "mkdir":
                at = self.there(args[0])
                os.mkdir(at)
            elif word == "lmkdir":
                at = os.path.abspath(args[0])
                os.mkdir(at)
            elif word == "rmdir":
                at = self.there(args[0])
                os.rmdir(at)
            elif word == "rm":
                for at in self.several(args):
                    try:
                        if os.path.isdir(at) and os.path.islink(at):
                            os.rmdir(at)        # only the link goes
                        else:
                            os.remove(at)
                    except OSError as e:
                        self.copier.explain(at, e)
            elif word == "rename":
                at, to = self.there(args[0]), self.there(args[1])
                if os.path.isdir(to):
                    to += "/" + os.path.basename(at)
                if os.path.exists(to):
                    at = to
                    raise OSError(17)
                os.rename(at, to)
            else:
                self.copier.error(f"there is no command {word}; help shows them")
        except OSError as e:
            self.copier.explain(at or self.there("."), e)
        return not self.copier.failed

    def go(self, sources, target):
        if sources:
            self.copier.into(sources, target)


def lines(source):
    """(command, whether its failure matters) until the end."""
    asks = source is sys.stdin and sys.stdin.isatty()
    while True:
        try:
            if asks:
                line = input("sftp> ")
            else:
                line = source.readline()
                if not line:
                    return
        except EOFError:
            print()
            return
        except KeyboardInterrupt:
            print()
            continue
        line = line.strip()
        if not line or line[0] == "#":
            continue
        if not asks:
            print("sftp> " + line)
        may_fail = line[0] == "-"
        line = line[1:].strip() if may_fail else line
        if line in ("exit", "quit", "bye"):
            return
        if line:
            yield line, not may_fail


status = 1
source = sys.stdin
try:
    if c.b and c.b != "-":
        source = open(c.b)
    session = Session(Remote("sftp", m[1], m[2], c.P and int(c.P), c.i))
    status = 0
    single = m[3] and session.there(m[3])
    if single and not os.path.isdir(single):
        copier = Copier("sftp")
        found = fitting(single) if os.path.isdir(os.path.dirname(single)) else [single]
        copier.into(found or [single], os.getcwd())
        status = int(copier.failed)
    else:
        if single:
            session.folder = session.remote.there(single)
        for line, matters in lines(source):
            try:
                worked = session.do(line)
            except KeyboardInterrupt:
                print("\nsftp: stopped; the last file may not be complete", file=sys.stderr)
                worked = False
            if not worked and matters and (c.b or source is not sys.stdin or not sys.stdin.isatty()):
                status = 1
                if c.b:
                    break
except Stop:
    pass
except OSError as e:
    print(f"sftp: {c.b or shown('')}: {e}", file=sys.stderr)
    status = 1
except KeyboardInterrupt:
    status = 130
finally:
    end()
sys.exit(status)
