"""Programs that go on somewhere else: on another machine with Plan Π, as they are at that moment, or a copy of them.

    moving.programs()                    those that run now: [(pid, name, titles of the windows)]
    moving.send("bob", pid)              it goes on there, and ends here
    moving.send("bob", pid, copy=True)   it goes on here and there

A program is its memory and the registers of the processor, which the kernel gives and takes (src/moving.c). To that
come its windows and the files in /home that it has used. All of it is written into one file, which linkd sends, and
startd makes a program of it there. Only then does the one here end: if anything goes wrong, it just goes on.

There, it is in the space /home/spaces/moved-NAME, which has limits: windows, and /home, which is really /home/shared/NAME/home
with the copies of its files. NAME is the machine that it came from, whose programs must be allowed to come ("may move here").

What stays behind: connections to the network, programs that it has started, and the terminal that it writes to."""
import os
import struct
import time

import _moving
import machine_files as machines
import planpi
import space_files
import ujson
from window import build, parse

HEAD, PAGE = 4 * 18 + 512 + 2 * 1024, 4096
DATA, HEAP, STACK = 0x80400000, 0x80800000, 0xBC400000
AT_ONCE = 64                                        # pages
MOST = 96 << 20                                     # bytes of it all
MOST_FILES, MOST_FILE = 32 << 20, 16 << 20
OWN = "pid", "space", "machine", "desktop"          # what windows say that means something on one machine only
WHY = {-1: "it has ended", -2: "it has rights of its own (it is the administrator's, or has a file in /limits), and stays where it is", -3: "it has the screen",
       -4: "it is busy with something that can't be interrupted: it waits for the keyboard or for another program, or was stopped",
       -5: "the two machines don't have exactly the same Plan Π: copy build/planpi.elf from one to the other", -6: "what came is damaged", -7: "there isn't enough memory"}


class MovingError(ValueError):
    """The text says what is wrong."""


def programs():
    """Those with windows, first the one started last."""
    out = []
    for pid, name, _, _ in planpi.tasks():
        if pid == planpi.getpid():
            continue
        titles = []
        for folder in (_read(f"/proc/{pid}/windows") or "").split("\n"):
            text = _read(folder + "/contents") if folder else None
            if text is not None:
                titles.append(parse(text)[0].get("title") or folder.rpartition("/")[2])
        if titles and "rights: usual" in (_read(f"/proc/{pid}/status") or "") or titles and (_space(pid) or "").startswith("moved-"):
            out.append((pid, name, titles))
    return sorted(out, reverse=True)


def find(what):
    """The pid of a program: a number, its name with or without .py, or the title of its window."""
    among = programs()
    if what.isdigit() and planpi.running(int(what)):
        return int(what)
    fits = [p for p in among if what.lower() in (p[1].lower(), p[1].lower().removesuffix(".py")) or what in p[2]]
    if not fits:
        raise MovingError(f"no program with a window is called {what}. There are: " + (", ".join(p[1].removesuffix(".py") for p in among) or "none"))
    if len(fits) > 1:
        raise MovingError(f"there is more than one {what}: use a number, " + " or ".join(str(p[0]) for p in fits))
    return fits[0][0]


def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except (OSError, UnicodeError):
        return None


def _space(pid):
    return (_read(f"/proc/{pid}/space") or "").strip() or None


# ---- writing it down ----
class Held:
    """A program that stands still while it is written down."""

    def __init__(self, pid):
        space = _space(pid)
        if space and any(p[0] == "/windows" and p[1] != "/windows" for p in space_files.load(space).places):
            raise MovingError("its windows are on another machine already")
        why = _moving.hold(pid)
        if why:
            raise MovingError(WHY.get(why, "it can't be moved"))
        self.pid = pid

    def __enter__(self):
        return self

    def __exit__(self, *_):
        _moving.go(self.pid)

    def names(self):
        """[(the name that it knows, the real one)] of the files that it has used, and of its windows"""
        lines = _moving.files(self.pid).split("\n")[:-1]
        return list(zip(lines[::2], lines[1::2]))

    def files(self):
        return [n for n in self.names() if n[0].startswith("/home/")]

    def write(self, to, with_files=True):
        """Returns the names of files that were too large to come along."""
        head = _moving.head(self.pid)
        _, heap_end, stack, data_end = struct.unpack("<4I", head[:16])
        about = {"planpi": planpi.version, "args": _arguments(self.pid), "windows": [], "files": []}
        contents, left, total = [], [], 0
        for name, real in self.names():
            if name.startswith("/windows/"):
                parts = []
                for path in _tree(real):
                    with open(f"{real}/{path}", "rb") as f:
                        contents.append(f.read())
                    parts.append([path, len(contents[-1])])
                about["windows"].append([name[9:], parts, _folders(real)])
        for name, real in self.files() if with_files else ():
            size = os.stat(real).st_size
            if size > MOST_FILE or total + size > MOST_FILES:
                left.append(name)
                continue
            total += size
            with open(real, "rb") as f:
                contents.append(f.read())
            about["files"].append([name, len(contents[-1])])
        pages, buffer, nothing = [], bytearray(AT_ONCE * PAGE), bytes(PAGE)
        view = memoryview(buffer)
        text = ujson.dumps(about).encode()
        with open(to, "wb") as f:
            f.write(len(text).to_bytes(4, "big") + text + head)
            for start, end in ((DATA, data_end), (HEAP, heap_end), (stack, STACK)):
                for offset in range(0, end - start, AT_ONCE * PAGE):     # the addresses themselves are too large for range()
                    at = start + offset
                    n = min(AT_ONCE * PAGE, end - at)
                    _moving.get(self.pid, at, view[:n])
                    full = [k for k in range(0, n, PAGE) if view[k:k + PAGE] != nothing]
                    f.write(struct.pack("<II", at, len(full)) + b"".join(struct.pack("<I", k) for k in full))
                    for k in full:
                        f.write(view[k:k + PAGE])
            f.write(struct.pack("<II", 0, 0))
            for data in contents:
                f.write(data)
        if os.stat(to).st_size > MOST:
            raise MovingError("it uses too much memory")
        return left


def _arguments(pid):
    text = (_read(f"/proc/{pid}/args") or "").rstrip("\n")
    return text.partition(" ")[2]


def _tree(folder, inside=""):
    out = []
    for name in sorted(os.listdir(folder)):
        path = f"{folder}/{name}"
        out += _tree(path, f"{inside}{name}/") if os.path.isdir(path) else [inside + name]
    return out


def _folders(folder, inside=""):
    out = []
    for name in sorted(os.listdir(folder)):
        if os.path.isdir(f"{folder}/{name}"):
            out += [inside + name] + _folders(f"{folder}/{name}", f"{inside}{name}/")
    return out


# ---- making it again ----
def space(name):
    """The space for programs that come from this machine. It must have limits, whoever has changed it."""
    where, home = "moved-" + name, f"{machines.SHARED}/{name}/home"
    if where not in space_files.names():
        s = space_files.Space(comments=[f"# Programs that have moved here from {name}, and all that they can use here."], limits=space_files.NO_NETWORK)
        s.put("/home", home, space_files.CHANGE)
        for folder in "/apps", "/bin":
            s.put(folder, folder, space_files.READ)
        s.hide_others()
        space_files.save(where, s)
    s = space_files.load(where)
    if not s.limits:
        raise MovingError(f"/home/spaces/{where} has no limits")
    if ("/windows", "/windows", space_files.CHANGE) not in s.places:
        raise MovingError(f"/windows in /home/spaces/{where} is not /windows")
    os.makedirs(home, exist_ok=True)
    return where


def _good(path, most=12):
    """Whether this is a relative path that stays below where it begins. It comes from another machine."""
    return isinstance(path, str) and 0 < len(path) < 400 and path.count("/") < most and all(w not in ("", ".", "..") and len(w.encode()) < 250 and all(c >= " " for c in w) for w in path.split("/"))


def _exactly(f, size):
    data = f.read(size)
    if len(data) != size:
        raise MovingError(WHY[-6])
    return data


def make(file, name):
    """Makes a program of what Held.write has written, on this machine or on the one with this name. Returns its pid."""
    windows, pid, done = [], 0, False
    try:
        with open(file, "rb") as f:
            size = int.from_bytes(_exactly(f, 4), "big")
            if size > 1000000:
                raise MovingError(WHY[-6])
            about = ujson.loads(_exactly(f, size))
            head = _exactly(f, HEAD)
            if about["planpi"] != planpi.version:
                raise MovingError(f"one machine has Plan Π {planpi.version}, and the other {str(about['planpi'])[:10]}: both need the same")
            args = about["args"]
            if not isinstance(args, str) or "\0" in args or any(not _good(n, 1) or any(not _good(p) or not isinstance(s, int) or s < 0 for p, s in parts) or not all(map(_good, folders))
                                                                 for n, parts, folders in about["windows"]) \
                    or any(not _good(n[6:]) or n[:6] != "/home/" or not isinstance(s, int) or s < 0 for n, s in about["files"]) or len(about["windows"]) > 16:
                raise MovingError(WHY[-6])
            where, home = space(name), f"{machines.SHARED}/{name}/home"
            folder = head[-1024:].split(b"\0")[0].decode()          # where it was started
            if folder.startswith("/home/") and _good(folder[6:]):
                os.makedirs(home + folder[5:], exist_ok=True)
            for window, _, _ in about["windows"]:
                for number in range(1, 100):
                    try:
                        real = "/windows/" + window + (f" {number}" if number > 1 else "")
                        os.mkdir(real)
                        windows.append(real)
                        break
                    except FileExistsError:
                        pass
                else:
                    raise MovingError("too many windows with the same name")
            others = "".join(f"/windows/{w[0]}\n{real}\n" for w, real in zip(about["windows"], windows) if "/windows/" + w[0] != real)
            pid = _moving.make(head, args, where, others)
            if pid < 0:
                raise MovingError(WHY.get(pid, "it can't be made here"))
            while True:
                at, count = struct.unpack("<II", _exactly(f, 8))
                if not at:
                    break
                if count > AT_ONCE:
                    raise MovingError(WHY[-6])
                for k in struct.unpack(f"<{count}I", _exactly(f, 4 * count)):
                    _moving.put(pid, at + k, _exactly(f, PAGE))
            for (_, parts, folders), real in zip(about["windows"], windows):
                if not _moving.own(pid, real):
                    raise MovingError("its window couldn't be made")
                for path in folders:
                    os.mkdir(f"{real}/{path}")
                own = b""
                for path, size in parts:
                    data = _exactly(f, size)
                    if path == "contents":
                        own = data                  # what the window itself is comes last: then it is shown
                    else:
                        with open(f"{real}/{path}", "wb") as to:
                            to.write(data)
                properties, text = parse(own.decode())
                properties = {k: v for k, v in properties.items() if k not in OWN}
                planpi.replace(real + "/contents", None, build(dict(properties, pid=pid, space=where), text))
            for path, size in about["files"]:
                _keep(home + path[5:], _exactly(f, size))
        _moving.go(pid)
        done = True
        return pid
    except (KeyError, TypeError, IndexError, UnicodeError, struct.error):
        raise MovingError(WHY[-6])
    finally:
        if not done:
            if pid > 0:
                planpi.kill(pid)
            for real in windows:
                _delete(real)


def _delete(folder):
    import shutil
    for _ in range(20):                             # the desktop may write there just now
        shutil.rmtree(folder, ignore_errors=True)
        if not os.path.exists(folder):
            break


def _keep(path, data):
    """A file that has come along. One that was here before, and is different, stays as NAME.before."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, "rb") as f:
            if f.read() == data:
                return
        os.replace(path, path + ".before")
    except FileNotFoundError:
        pass
    with open(path, "wb") as f:
        f.write(data)


# ---- to another machine ----
def why_not(name):
    """What to say if nothing can be sent to this machine now; else None."""
    if name not in machines.names():
        return f"there is no machine {name}"
    if not machines.running():
        return "connections are off on this machine"
    if not os.path.exists(f"{machines.FAR}/{name}/moves"):
        return f"{name} isn't connected, or has an older Plan Π"
    return None


def send(name, pid, copy=False, with_files=True):
    """Has the program go on there; without copy, it ends here. Returns the names of files that were too large to come
    along. MovingError says why it couldn't be done: then nothing has changed here."""
    wrong = why_not(name)
    if wrong:
        raise MovingError(wrong)
    far, number = f"{machines.FAR}/{name}", "%08x" % int.from_bytes(os.urandom(4), "big")
    file, answers = f"{far}/leaving/{number}", f"{far}/moved"
    held = Held(pid)
    try:
        with held:
            os.makedirs(far + "/leaving", exist_ok=True)
            left = held.write(file, with_files)
            if copy:
                _moving.go(pid)                     # it needn't wait for the other one
            planpi.append(far + "/leave", f"{number} go\n")
            wrong = _answer(answers, number, f"{far}/moves")
            if wrong:
                raise MovingError(f"{name}: {wrong}")
            if not copy:
                real = [r for n, r in held.names() if n.startswith("/windows/")]
                planpi.kill(pid)
                for folder in real:
                    _delete(folder)
        return left
    finally:
        _tidy(file)
        if not os.path.exists(far + "/moves"):      # the connection is gone, and with it all that was for it
            _tidy(answers, far + "/leaving", far)


def _tidy(*paths):
    for path in paths:
        try:
            os.rmdir(path) if os.path.isdir(path) else os.remove(path)
        except OSError:
            pass


def _answer(file, number, connected):
    quiet = 0
    while quiet < 60:
        for line in (_read(file) or "").split("\n"):
            if line[:9] == number + " ":
                return line[9:]
        if not os.path.exists(connected):
            time.sleep(0.5)
            if number not in (_read(file) or ""):
                return "the connection was lost; if it runs there all the same, there are two now"
        time.sleep(0.1)
        quiet += 0.1
    return "it doesn't answer"
