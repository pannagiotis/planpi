"""Files here at the left, those of a server at the right: copies them either way, with FTP or SFTP.

FTP is spoken by /bin/ftpc.py, SFTP by /bin/far.py, both limited programs: what a server says can only reach those. This window
looks through what they bring, and moves the files. Servers are kept in /home/ftp/servers, without their passwords."""
import json
import os
import re
import select
import shutil
import sys
import time
from errno import EACCES, EPERM

import notice
import planpi
from command import size_text
from remote import REASONS
from saving import explain, move
from window import Window, dialog

SERVERS, NOTES = "/home/ftp/servers", "/home/ssh/far"
KINDS = ("tls", "FTP with TLS", 21), ("implicit", "FTP, TLS at once", 990), ("sftp", "SFTP (SSH)", 22), ("plain", "FTP, not encrypted", 21)
PIECE, AHEAD = 131072, 3                        # of a file that is sent: bytes; pieces that lie ready
TOP, BOTTOM, MIDDLE = 104, 62, 8                # height of what is above and below the lists; the space between them
MENU = "Copy to the other side", "Open", "Edit", "New folder", "Rename", "Delete", "Select all", "Look again"
MOST_DEEP = 40
SIDE_BUTTONS = "Up", "Open", "Edit", "New folder", "Rename", "Delete"
HERE, THERE = 0, 1
FOLDER = f"/tmp/ftp/{os.getpid()}"
COPIES = f"/tmp/server-files/{os.getpid()}"    # of files that are open in other programs; the helper can't reach these
MOST_OPEN = 1000000, 20000000                   # bytes of a text, and of something else, that can be opened
PICTURES = ".ppm", ".png", ".jpg", ".jpeg", ".gif", ".webp"


class Trouble(Exception):
    """Something didn't work. again: whether it could the next time, because the connection broke."""

    def __init__(self, text, again=False):
        super().__init__(text)
        self.again = again


class Stop(Exception):
    """The user doesn't want it any more."""


def usable(name):
    return isinstance(name, str) and 0 < len(name) < 256 and name not in (".", "..") and all(c >= " " and c not in "/\x7f" for c in name)


def checked(entries):
    """What the helper says of a folder, as far as it can be true: [(name, folder, file or link, size, time)]"""
    out, seen = [], set()
    for e in entries if isinstance(entries, list) else ():
        if (isinstance(e, list) and len(e) == 4 and usable(e[0]) and e[0] not in seen and e[1] in ("folder", "file", "link")
                and isinstance(e[2], int) and e[2] >= 0 and (e[3] is None or isinstance(e[3], int))):
            seen.add(e[0])
            out.append(tuple(e))
    return out


def join(folder, name):
    return folder.rstrip("/") + "/" + name


def above(folder):
    return folder.rstrip("/").rpartition("/")[0] or "/"


# ---- the two ways to a server. All that takes time is a generator: it yields True when it could go on at once, else None ----
class Ftp:
    def __init__(self, account):
        os.makedirs(FOLDER, exist_ok=True)
        for name in os.listdir(FOLDER):
            os.remove(f"{FOLDER}/{name}")
        self.number, self.answers, self.news = 0, {}, []
        self.watch = planpi.Watch(FOLDER)
        _, pids, self.pipe = planpi.shell(f"/bin/ftpc.py {FOLDER} {os.getpid()}", "/", FOLDER + "/output", True)
        if not pids:
            raise Trouble("/bin/ftpc.py can't be started")
        self.pid = pids[0]
        planpi.feed(self.pipe, json.dumps(account) + "\n")

    def close(self):
        planpi.feed(self.pipe, None)
        if planpi.running(self.pid):
            planpi.kill(self.pid)
        shutil.rmtree(FOLDER, ignore_errors=True)

    def alive(self):
        return planpi.running(self.pid)

    def listen(self):
        for line in (planpi.take(FOLDER + "/said") or "").split("\n") if planpi.changes(FOLDER + "/said") else ():
            try:
                number, *rest = json.loads(line)
                if number == 0:
                    self.news.append(rest)
                elif number == self.number:
                    self.answers[number] = rest
            except (ValueError, TypeError):
                pass

    def read(self, name):
        """A number that the helper has written for this order; an old one means nothing any more."""
        try:
            with open(f"{FOLDER}/{name}") as f:
                number, _, text = f.read(40).partition(" ")
            return int(text) if text.isdigit() and number == str(self.number) else None
        except OSError:
            return None

    def ask(self, what, *args, meanwhile=None):
        self.number += 1
        planpi.append(FOLDER + "/do", json.dumps([self.number, what] + list(args)) + "\n")
        try:
            while self.number not in self.answers:
                if not self.alive():
                    self.listen()
                    if self.number not in self.answers:
                        raise Trouble("The connection has ended")
                    break
                if meanwhile:
                    meanwhile()
                yield
                self.listen()
        except GeneratorExit:
            planpi.replace(FOLDER + "/stop", None, str(self.number))
            raise
        how, *more = self.answers.pop(self.number)
        if how == "ok":
            return more[0] if more else None
        text = "".join(c for c in str(more[0] if more else "") if c >= " ")[:300] or "it didn't work"
        raise Trouble(text, how == "lost")

    def list(self, path):
        return checked((yield from self.ask("list", path)))

    def what(self, path):
        return (yield from self.ask("what", path))

    def mkdir(self, path): yield from self.ask("mkdir", path)
    def rmdir(self, path): yield from self.ask("rmdir", path)
    def delete(self, path): yield from self.ask("delete", path)
    def rename(self, path, to): yield from self.ask("rename", path, to)

    def get(self, path, size, to, progress, again):
        yield from self.ask("get", path, size, again, meanwhile=lambda: progress(self.read("at") or 0))
        move(FOLDER + "/down", to)

    def put(self, file, size, path, progress):
        """The helper can't read files here: it gets the pieces it wants; the first one also twice, when the connection broke meanwhile."""
        given = set()

        def bring():
            want, mine = self.read("want"), f"up-{self.number}-"
            progress(self.read("at") or 0)
            if want is None:
                return
            for name in os.listdir(FOLDER):
                if name[:3] == "up-" and (not name.startswith(mine) or int(name[len(mine):]) < want):
                    os.remove(f"{FOLDER}/{name}")
            for at in [a for a in given if a < want or a >= want + AHEAD * PIECE]:
                given.discard(at)
            for at in range(want, min(size, want + AHEAD * PIECE), PIECE):
                if (at == want or at not in given) and not os.path.exists(f"{FOLDER}/{mine}{at}"):
                    f.seek(at)
                    planpi.replace(f"{FOLDER}/{mine}{at}", None, f.read(min(PIECE, size - at)))
                    given.add(at)
        with open(file, "rb") as f:
            yield from self.ask("put", path, size, meanwhile=bring)


class Sftp:
    """far asks for the password itself, and gives a folder that only this program can use."""

    def __init__(self, user, host, port):
        self.name = f"ftp-{os.getpid()}"
        self.root, self.note = "/far/" + self.name, f"{NOTES}/{self.name}"
        self.pid = planpi.spawn("/bin/far.py", "--for", f"ftp:{os.getpid()}", "-w", "-p", str(port), f"{user}@{host}:/", self.name)
        self.watch = None

    def close(self):
        try:
            os.remove(self.note)
        except OSError:
            pass
        if planpi.running(self.pid):
            planpi.kill(self.pid)

    def alive(self):
        """When it is connected it goes on in the background, with another number."""
        return planpi.running(self.pid) or os.path.isdir(self.root)

    def ready(self):
        """Its home there, when it is connected."""
        if os.path.isdir(self.root) and os.path.exists(self.note):
            with open(self.note) as f:
                lines = f.read().split("\n")
            if len(lines) > 1 and lines[1][:1] == "/":
                return lines[1]

    def tried(self, f, *args):
        try:
            return f(*args)
        except OSError as e:
            raise Trouble(REASONS.get(e.errno, str(e)), e.errno in (4, 5, 110))

    def list(self, path):
        yield True

        def look():
            out = []
            for name in os.listdir(self.root + path):
                about = os.stat(join(self.root + path, name))
                folder = bool(about.st_mode & 0x4000)
                out.append((name, "folder" if folder else "file", 0 if folder else about.st_size, about.st_mtime))
            return [e for e in out if usable(e[0])]
        return self.tried(look)

    def what(self, path):
        yield True
        return "folder" if os.path.isdir(self.root + path) else "file"

    def is_link(self, path):
        return os.path.islink(self.root + path)

    def mkdir(self, path):
        yield True
        self.tried(os.mkdir, self.root + path)

    def rmdir(self, path):
        yield True
        self.tried(os.rmdir, self.root + path)

    def delete(self, path):
        yield True
        self.tried(os.remove, self.root + path)

    def rename(self, path, to):
        yield True
        self.tried(os.rename, self.root + path, self.root + to)

    def copy(self, source, target, at, progress):
        with source, target:
            source.seek(at)
            while True:
                data = self.tried(source.read, PIECE)
                if not data:
                    return
                self.tried(target.write, data)
                at += len(data)
                progress(at)
                yield True

    def get(self, path, size, to, progress, again):
        """Beside its place first, so that never half a file is there."""
        os.makedirs(FOLDER, exist_ok=True)
        part = FOLDER + "/down"
        have = os.stat(part).st_size if again and os.path.exists(part) else 0
        yield from self.copy(self.tried(open, self.root + path, "rb"), open(part, "ab" if have else "wb"), have, progress)
        move(part, to)

    def put(self, file, size, path, progress):
        yield from self.copy(open(file, "rb"), self.tried(open, self.root + path, "wb"), 0, progress)


# ---- servers that are known ----
def load(path):
    out = {}
    try:
        with open(path) as f:
            for line in f.read(4000).split("\n"):
                name, colon, value = line.partition(": ")
                if colon:
                    out[name] = value.strip()
    except (OSError, UnicodeError):
        pass
    return out


def known():
    try:
        return sorted(n for n in os.listdir(SERVERS) if n[0] != ".")
    except OSError:
        return []


def file_of(account):
    default = next(k[2] for k in KINDS if k[0] == account["kind"])
    return f"{SERVERS}/{account['user']}@{account['host']}" + (f":{account['port']}" if account["port"] != default else "")


def fingerprint(text):
    return ":".join(text[i:i + 2].upper() for i in range(0, len(text), 2))


def understand(text, user, kind):
    """The account from what was typed: also ftp://ann@server:2121"""
    m = re.match(r"(?:(ftps?|ftpes|sftp)://)?(?:([^@/\s]+)@)?([A-Za-z0-9.-]+)(?::(\d+))?/?$", text.strip())
    if not m or m[3][0] in "-.":
        raise Trouble("Which server? For example 192.168.1.20 or files.example.org:2121")
    kind = {"sftp": "sftp", "ftps": "implicit"}.get(m[1], kind)
    port = int(m[4]) if m[4] else next(k[2] for k in KINDS if k[0] == kind)
    user = m[2] or user.strip() or ("" if kind == "sftp" else "anonymous")
    if not 0 < port < 65536:
        raise Trouble("A port is a number from 1 to 65535")
    if not re.match(r"[^\s@:/][^\s:/]*$", user) or user[0] == "-":
        raise Trouble("Say who you are there")
    return {"host": m[3], "port": port, "user": user, "kind": kind}


def program_for(name):
    """Never the file itself: a program that comes from a server is only shown."""
    name = name.lower()
    return "/apps/pictures.py" if name.endswith(PICTURES) else "/apps/writer.py" if name.endswith(".docx") else "/apps/editor.py"


def is_text(path):
    try:
        with open(path) as f:
            while f.read(65536):
                pass
        return True
    except UnicodeError:
        return False


class Opened:
    """A file of the server that a program here has: when that saves its copy, it goes back to the server."""

    def __init__(self, server, path, file, entry, pid):
        self.server, self.path, self.file, self.pid = server, path, file, pid
        self.there = entry                          # (size, time) on the server, to see whether somebody else changes it
        self.sent = planpi.changes(file)            # what the server has
        self.tried = self.sent                      # what was sent, or not wanted there

    def waits(self):
        """Whether something is saved that the server doesn't have."""
        return planpi.changes(self.file) not in (0, self.sent)


def to_front(pid):
    from window import change
    for name in os.listdir("/windows"):
        if load(f"/windows/{name}/contents").get("pid") == str(pid):
            change("/windows/" + name, front=time.ticks_ms(), minimized=None)
            return


# ---- the window ----
class Side:
    def __init__(self, w, number, title):
        self.w, self.number, self.name = w, number, "ab"[number]
        self.folder, self.entries, self.lines = None, [], []
        self.sort_by, self.backwards = 0, False
        n = self.name
        w.add("text", n + " title", title, y=TOP - 34 + 5, height=16, color="blue")
        for text in SIDE_BUTTONS:
            w.add("button", f"{n} {text}", text, y=TOP - 34, height=26)
        w.add("field", n + " folder", "", y=TOP - 2, height=26)
        w.add("list", n + " files", y=TOP + 28, height=-BOTTOM - 2, icons="yes", multiple="yes", columns="0 -88 -140", header="Name|Size|Changed", menu="|".join(MENU))

    def place(self, x, width):
        w, n = self.w, self.name
        w[n + " title"].set(x=x, width=56)
        right = x + width
        for text in reversed(SIDE_BUTTONS):
            right -= len(text) * 8 + 10
            w[f"{n} {text}"].set(x=right, width=len(text) * 8 + 8)
        w[n + " folder"].set(x=x, width=width)
        w[n + " files"].set(x=x, width=width)

    def show(self, folder, entries, select=()):
        """entries: [(name, what it is, size, time)]"""
        from window import change
        before, self.folder = self.folder, folder
        keys = (lambda e: e[0].lower()), (lambda e: e[2]), (lambda e: e[3] or 0)
        entries = sorted(sorted(entries, key=lambda e: e[0].lower()), key=keys[self.sort_by], reverse=self.backwards)
        entries.sort(key=lambda e: e[1] == "file")
        self.entries = ([("..", "folder", 0, None)] if folder != "/" else []) + entries
        lines = ["\t".join(("up" if e[0] == ".." else "folder" if e[1] == "folder" else "file", e[0] + (" (link)" if e[1] == "link" else ""), size_text(e[2]) if e[1] == "file" else "",
                            time.strftime("%d.%m.%y %H:%M", time.localtime(e[3])) if e[3] else "")) for e in self.entries]
        change(self.w[self.name + " files"].folder, "\n".join(lines), selected=" ".join(str(i) for i, e in enumerate(self.entries) if e[0] in select))
        if folder != before:                        # else the user may be typing there
            self.w[self.name + " folder"].text = folder

    def empty(self, text=""):
        self.folder, self.entries = None, []
        self.w[self.name + " files"].text = text
        self.w[self.name + " folder"].text = ""

    def chosen(self):
        numbers = [int(n) for n in self.w[self.name + " files"].get("selected", "").split() if n.isdigit()]
        return [self.entries[n] for n in numbers if n < len(self.entries) and self.entries[n][0] != ".."]


def wrapped(text, width=60):
    out = []
    for line in text.split("\n"):
        while len(line) > width:
            cut = line.rfind(" ", 0, width)
            cut = cut if cut > 0 else width
            out.append(line[:cut])
            line = line[cut:].lstrip()
        out.append(line)
    return "\n".join(out)


class Program:
    def __init__(self):
        w = self.w = Window("FTP", width=820, height=540, x=100, y=60)
        w.add("button", "servers", "Servers", x=8, y=8, width=92, height=26, drop="")
        w.add("text", "t1", "Server", x=108, y=13, color="blue")
        w.add("field", "host", "", x=160, y=8, width=200, height=26)
        w.add("text", "t2", "User", x=370, y=13, color="blue")
        w.add("field", "user", "", x=406, y=8, width=116, height=26)
        w.add("text", "t3", "Password", x=532, y=13, color="blue")
        w.add("field", "password", "", x=600, y=8, width=-8, height=26, secret="yes")
        w.add("button", "kind", KINDS[0][1], x=8, y=38, width=172, height=26, drop="|".join(k[1] for k in KINDS))
        w.add("button", "connect", "Connect", x=188, y=38, width=100, height=26)
        w.add("text", "state", "Not connected", x=298, y=43, width=-8, height=16, color="grey")
        self.sides = Side(w, HERE, "Plan Π"), Side(w, THERE, "Server")
        w.add("button", "send", "Send →", y=-BOTTOM + 4, width=90, height=28)
        w.add("button", "get", "← Get", y=-BOTTOM + 4, width=90, height=28)
        w.add("button", "stop", "Stop", x=-72, y=-BOTTOM + 4, width=64, height=28)
        w.add("text", "at", "", y=-BOTTOM + 10, width=-80, height=16, x=208)
        w.add("text", "notice", notice.REMOTE.replace("\n", " "), x=8, y=-22, width=-8, height=16, color="red")
        w.set(focus="host")
        self.kind, self.server, self.account = "tls", None, None
        self.task, self.name = None, ""             # what is being done: a generator, and how it is called
        self.next = None                            # what comes after it
        self.policy = None                          # "all" or "none": the answer for all files that exist already
        self.said = self.shown = None
        self.done = self.count = 0
        self.opened, self.copies = [], 0            # files of servers that are open here
        self.seen_here = 0
        self.last = HERE                            # where the user was last
        self.place()
        self.offer()
        self.look_here("/home")

    def place(self):
        width = (self.w.size()[0] - 16 - MIDDLE) // 2
        self.sides[HERE].place(8, width)
        self.sides[THERE].place(8 + width + MIDDLE, width)
        self.w["send"].set(x=8)
        self.w["get"].set(x=106)

    def offer(self):
        names = known()
        now = self.account and os.path.basename(file_of(self.account))
        self.menu = [("use", n) for n in names[:20]] + ([("forget", now)] if now in names else [])
        self.w["servers"].set(drop="|".join((n if do == "use" else "Forget " + n).replace("|", "-") for do, n in self.menu) or "None is known yet")

    def say(self, text, color="black"):
        self.w["at"].set(color=color)
        self.w["at"].text = text

    def state(self, text, color="grey"):
        self.w["state"].set(color=color)
        self.w["state"].text = text

    def alert(self, text):
        text = text.strip()
        dialog("FTP", wrapped(text[:1].upper() + text[1:] + ("" if text[-1:] in ".!?" else ".")))

    # ---- one thing at a time ----
    def begin(self, name, task):
        if self.task and self.name.startswith("looking"):
            self.next = name, task                  # that is over soon
            return True
        if self.task:
            task.close()
            self.say(f"One moment: {self.name}. \"Stop\" ends it.", "red")
            return False
        self.task, self.name, self.policy, self.next = task, name, None, None
        self.done = self.count = 0
        return True

    def step(self):
        """Goes on with it. Returns whether it could go on at once."""
        at_once = self.go_on()
        if not self.task and self.next:
            if self.account:
                self.begin(*self.next)
            self.next = None
        return at_once

    def go_on(self):
        try:
            return next(self.task)
        except StopIteration:
            self.task = None
        except Stop:
            self.task = None
            self.say("Stopped", "grey")
        except Trouble as e:
            self.task = None
            self.say("")
            if self.server and not self.server.alive():
                self.disconnect()
            self.alert(str(e))
        except OSError as e:
            self.task = None
            self.say("")
            self.alert(str(REASONS.get(e.errno, e)))
        return True

    def drop_task(self):
        task, self.task, self.next = self.task, None, None
        if task:
            task.close()

    def stop(self):
        if self.task:
            self.drop_task()
            if not self.account:
                self.disconnect()
            self.say(f"Stopped: {self.name}", "grey")
            if self.server and self.sides[THERE].folder:
                self.begin("looking at the server's folder", self.look_there(self.sides[THERE].folder))

    # ---- connecting ----
    def fill(self, name):
        about = load(f"{SERVERS}/{name}")
        user, _, host = name.rpartition("@")
        self.w["host"].text, self.w["user"].text, self.w["password"].text = host, user, ""
        self.kind = about.get("kind") if any(k[0] == about.get("kind") for k in KINDS) else "tls"
        self.w["kind"].text = next(k[1] for k in KINDS if k[0] == self.kind)
        self.w.set(focus="password")

    def connect(self):
        account = understand(self.w["host"].text, self.w["user"].text, self.kind)
        password = self.w["password"].text
        if account["user"] == "anonymous" and not password:
            password = "anonymous@"
        elif not password and account["kind"] != "sftp":
            raise Trouble("Type the password, too. Plan Π doesn't keep it.")
        self.w["user"].text = account["user"]
        file = file_of(account)
        about = load(file)
        if account["kind"] == "plain" and about.get("kind") != "plain" and not self.unsafe(f"\"{KINDS[3][1]}\" is chosen."):
            return
        while True:
            self.state(f"Connecting to {account['host']}...")
            if account["kind"] == "sftp":
                self.server = Sftp(account["user"], account["host"], account["port"])
                while not (home := self.server.ready()):
                    if not self.server.alive():
                        self.disconnect()           # far has said why, in a window
                        return
                    yield
                secure = "SSH"
                break
            self.server = Ftp(dict(account, password=password, pin=about.get("certificate", "")))
            news = yield from self.first_news()
            if news[0] == "connected" and len(news) == 3 and isinstance(news[1], str) and news[1][:1] == "/" and all(c >= " " for c in news[1]):
                home, secure = news[1], str(news[2])[:20]
                break
            self.disconnect()
            if news[0] == "plain":
                if not self.unsafe("This server can't encrypt."):
                    return
                account["kind"] = self.kind = "plain"
                self.w["kind"].text = KINDS[3][1]
                file = file_of(account)
            elif news[0] == "certificate" and len(news) == 3 and re.match("[0-9a-f]{64}$", str(news[1])):
                if not self.trust(account["host"], news[1], str(news[2])[:200], about.get("certificate")):
                    return
                about["certificate"] = news[1]
            else:
                raise Trouble(str(news[1] if len(news) > 1 else "It didn't work")[:300])
        self.account = account
        self.w["password"].text = ""
        about["kind"] = account["kind"]
        try:
            os.makedirs(SERVERS, exist_ok=True)
            planpi.replace(file, None, "".join(f"{k}: {v}\n" for k, v in about.items()))
        except OSError:
            pass                                    # then it isn't known the next time
        self.offer()
        self.w["connect"].text = "Disconnect"
        who = f"{account['user']} at {account['host']}"
        self.state(f"{who}, NOT ENCRYPTED" if account["kind"] == "plain" else f"{who}, encrypted ({secure})", "red" if account["kind"] == "plain" else "green")
        self.say("")
        for o in self.opened:
            if o.server == file:
                o.tried = o.sent                    # what couldn't be sent before
        yield from self.look_there(home)

    def first_news(self):
        while True:
            self.server.listen()
            for news in self.server.news:
                if isinstance(news, list) and news and news[0] != "text":
                    return news
            self.server.news = []
            if not self.server.alive():
                return "refused", "The connection didn't work"
            yield

    def unsafe(self, why):
        return dialog("FTP: not encrypted", why + "\n\nEverybody on the way can read the password and the files,\nand change them. Only do this at home, with a password\nthat you use nowhere else.",
                      ("Connect anyway", "Cancel")) == "Connect anyway"

    def trust(self, host, now, why, before):
        shown = fingerprint(now)
        text = f"{shown[:48]}\n{shown[48:]}"
        if before:
            text = (f"THE CERTIFICATE OF {host[:40]} HAS CHANGED.\n\nMaybe its owner made a new one. Or somebody is in between, and\nwants the password. Ask the owner whether this is it (SHA-256):\n\n" + text)
        else:
            text = (f"{host[:50]} can't prove who it is:\n{why}.\n\nThat is usual for servers at home, which make their own.\nIs this its certificate (SHA-256)? The server's owner can say:\n\n" + text)
        yes = "Trust the new one" if before else "Yes, trust it"
        return dialog("FTP: is it the right server?", text, (yes, "Cancel")) == yes

    def disconnect(self):
        if self.server:
            self.server.close()
        self.server = self.account = None
        self.w["connect"].text = "Connect"
        self.state("Not connected")
        self.sides[THERE].empty()
        self.offer()

    # ---- looking ----
    def look_here(self, folder, select=()):
        try:
            entries = []
            for name in os.listdir(folder):
                if name[0] == ".":
                    continue
                try:
                    about = os.stat(join(folder, name))
                except OSError:
                    continue                        # just deleted
                is_folder = os.path.isdir(join(folder, name))
                entries.append((name, "folder" if is_folder else "file", 0 if is_folder else about.st_size, about.st_mtime))
        except OSError as e:
            if folder != "/":
                self.say(f"{folder}: {REASONS.get(e.errno, e)}", "red")
            return False
        self.seen_here = planpi.changes(folder)
        self.sides[HERE].show(folder, entries, select)
        return True

    def look_there(self, folder, select=()):
        entries = yield from self.server.list(folder)
        self.sides[THERE].show(folder, entries, select)

    def look(self, side, folder, select=()):
        if side == HERE:
            self.look_here(folder, select)
        elif self.server and self.account:
            self.begin("looking at the server's folder", self.look_there(folder, select))

    def open(self, side, entry):
        s = self.sides[side]
        name, kind = entry[:2]
        if name == "..":
            self.up(side)
        elif kind == "folder":
            self.look(side, join(s.folder, name))
        elif kind == "link":
            self.begin("looking what that is", self.open_link(entry))
        else:
            self.copy(side, [entry])

    def open_link(self, entry):
        path = join(self.sides[THERE].folder, entry[0])
        if (yield from self.server.what(path)) == "folder":
            yield from self.look_there(path)
        else:
            yield from self.get_all([(entry[0], "file", None, entry[3])])

    def up(self, side):
        s = self.sides[side]
        if s.folder and s.folder != "/":
            self.look(side, above(s.folder), [os.path.basename(s.folder)])

    # ---- copying ----
    def copy(self, side, entries):
        if not self.account:
            return self.say("Connect to a server first", "red")
        if not entries:
            return self.say("Select files first, " + ("at the left" if side == HERE else "at the right"), "red")
        if side == HERE:
            self.begin("sending files", self.send_all(entries))
        else:
            self.begin("getting files", self.get_all(entries))

    def progress(self, name, size, how):
        start, told = time.ticks_ms(), [0, 0, None]

        def tell(at):
            now = time.ticks_ms()
            if told[2] is None:
                told[2] = at                        # from where it goes on
            if time.ticks_diff(now, told[0]) < 400 and at != size:
                return
            told[0] = now
            took = max(time.ticks_diff(now, start), 1)
            left = f" of {size_text(size)}, {min(at * 100 // size, 100)}%" if size else ""
            speed = f", {size_text(max(at - told[2], 0) * 1000 // took)}/s" if took > 1000 else ""
            self.say(f"{how} {name[:30]}: {size_text(at)}{left}{speed}" + (f"   ({self.done} done)" if self.done else ""))
        return tell

    def may_replace(self, name, where, old, new):
        """Whether a file may go where one is already. Asks, but not again after "all"."""
        if self.policy is None:
            answer = dialog("FTP", wrapped(f"{name} is there already, {where}:\n{size_text(old[2] or 0)}{date(old[3])}. The new one: {size_text(new[2] or 0)}{date(new[3])}"),
                            ("Replace", "Skip", "Replace all", "Skip all", "Stop"))
            if answer in (None, "Stop"):
                raise Stop
            if answer in ("Replace", "Skip"):
                return answer == "Replace"
            self.policy = "all" if answer == "Replace all" else "none"
        return self.policy == "all"

    def tried(self, make, name):
        """A file; when the connection breaks for good, the user can say that it should go on."""
        again = False
        while True:
            try:
                yield from make(again)
                self.done += 1
                return
            except Trouble as e:
                if not e.again:
                    raise Trouble(f"{name}: {e}")
                if dialog("FTP", wrapped(f"{name}: {e}. Only a part of it was copied."), ("Try again", "Stop")) != "Try again":
                    raise Stop
                again = True
            except OSError as e:
                raise Trouble(explain(name, e))

    def send_all(self, entries):
        here, there = self.sides[HERE].folder, self.sides[THERE].folder
        have = {e[0]: e for e in self.sides[THERE].entries}
        for e in entries:
            yield from self.send(e, here, there, have, 0)
        self.say(f"Sent: {self.done} file{'' if self.done == 1 else 's'}", "green")
        self.name = "looking at the server's folder"
        yield from self.look_there(there, [e[0] for e in entries])

    def send(self, entry, here, there, have, deep):
        name = entry[0]
        file, path, old = join(here, name), join(there, name), have.get(name)
        if not usable(name) or deep > MOST_DEEP:
            raise Trouble(f"{name} can't be sent")
        if entry[1] == "folder":
            if old and old[1] == "file":
                raise Trouble(f"{name} is a file on the server, and a folder here")
            if old:
                inside = {e[0]: e for e in (yield from self.server.list(path))}
            else:
                yield from self.server.mkdir(path)
                inside = {}
            for n in sorted(os.listdir(file)):
                about = os.stat(join(file, n))
                folder = os.path.isdir(join(file, n))
                yield from self.send((n, "folder" if folder else "file", 0 if folder else about.st_size, about.st_mtime), file, path, inside, deep + 1)
            return
        if old and old[1] == "folder":
            raise Trouble(f"{name} is a folder on the server, and a file here")
        size = os.stat(file).st_size
        if old and not self.may_replace(name, "on the server", old, (name, "file", size, entry[3])):
            return
        yield from self.tried(lambda again: self.server.put(file, size, path, self.progress(name, size, "Sending")), name)

    def get_all(self, entries):
        here, there = self.sides[HERE].folder, self.sides[THERE].folder
        self.links = 0
        for e in entries:
            yield from self.fetch(e, there, here, 0)
        self.look_here(here, [e[0] for e in entries])
        self.say(f"Got: {self.done} file{'' if self.done == 1 else 's'}" + (f"; {self.links} link{'' if self.links == 1 else 's'} left out" if self.links else ""), "green")

    def fetch(self, entry, there, here, deep):
        name, kind, size, when = entry
        path, file = join(there, name), join(here, name)
        if deep > MOST_DEEP:
            raise Trouble("These folders are too deep")
        if len(name.encode()) > 255:
            raise Trouble(f"{name[:50]}...: this name is too long for Plan Π")
        if kind == "link" or kind == "folder" and deep and isinstance(self.server, Sftp) and self.server.is_link(path):
            self.links += 1                         # it could lead anywhere, also back
            return
        if kind == "folder":
            if os.path.exists(file) and not os.path.isdir(file):
                raise Trouble(f"{name} is a folder on the server, and a file here")
            try:
                if not os.path.isdir(file):
                    os.mkdir(file)
            except OSError as e:
                raise Trouble(explain(file, e))
            for e in (yield from self.server.list(path)):
                yield from self.fetch(e, path, file, deep + 1)
            return
        if os.path.isdir(file):
            raise Trouble(f"{name} is a file on the server, and a folder here")
        if os.path.exists(file):
            about = os.stat(file)
            if not self.may_replace(name, "here", (name, "file", about.st_size, about.st_mtime), entry):
                return
        yield from self.tried(lambda again: self.server.get(path, size, file, self.progress(name, size, "Getting"), again), name)

    # ---- opening files in other programs ----
    def open_in(self, side, entry, edit):
        """edit: as a text, whatever it is."""
        name, kind = entry[:2]
        if kind == "folder":
            return self.say("That is a folder", "red") if edit else self.open(side, entry)
        if side == THERE:
            return self.begin("opening a file", self.open_there(entry, edit))
        path = join(self.sides[HERE].folder, name)
        try:
            self.start(path, edit, os.stat(path).st_size)
        except Trouble as e:
            self.alert(str(e))
        except OSError as e:
            self.alert(str(REASONS.get(e.errno, e)))

    def start(self, path, edit, size):
        """Returns the number of the program."""
        program, name = "/apps/editor.py" if edit else program_for(path), os.path.basename(path)
        self.check_size(name, program, size)
        if program == "/apps/editor.py" and not is_text(path):
            raise Trouble(f"This is not a text: {name}")
        return planpi.spawn(program, path)

    def check_size(self, name, program, size):
        most = MOST_OPEN[program != "/apps/editor.py"]
        if size and size > most:
            raise Trouble(f"Too large to open: {name}, {size_text(size)}. Up to {size_text(most)} is possible")

    def open_there(self, entry, edit):
        name, kind, size, when = entry
        path, server = join(self.sides[THERE].folder, name), file_of(self.account)
        if kind == "link":
            if (yield from self.server.what(path)) == "folder":
                if edit:
                    raise Trouble("This link leads to a folder")
                return (yield from self.look_there(path))
            size = None
        self.check_size(name, "/apps/editor.py" if edit else program_for(name), size)
        if len(name.encode()) > 63:
            raise Trouble(f"{name[:50]}...: this name is too long for Plan Π")
        for o in self.opened:
            if (o.server, o.path) == (server, path) and planpi.running(o.pid):
                to_front(o.pid)
                return self.say(f"{name} is open already", "green")
        self.copies += 1
        folder = f"{COPIES}/{self.copies}"
        os.makedirs(folder)
        try:
            file = join(folder, name)
            yield from self.tried(lambda again: self.server.get(path, size, file, self.progress(name, size, "Getting"), again), name)
            pid = self.start(file, edit, os.stat(file).st_size)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        self.opened.append(Opened(server, path, file, (entry[2], when), pid))
        self.say(f"{name} is open. When you save it, it goes back to the server", "green")

    def look_opened(self):
        """Sends what was saved, and forgets what isn't open any more."""
        for o in self.opened[:]:
            now = planpi.changes(o.file)
            if o.waits():
                if now == o.tried:
                    continue
                if self.account and file_of(self.account) == o.server:
                    return self.begin("sending files", self.send_back(o, now))
                o.tried = now
                self.say(f"{os.path.basename(o.path)[:30]} is NOT on the server: connect again", "red")
            elif not planpi.running(o.pid):
                self.opened.remove(o)
                shutil.rmtree(os.path.dirname(o.file), ignore_errors=True)

    def send_back(self, o, now):
        name, folder = os.path.basename(o.path), above(o.path)
        o.tried = now                               # not again and again if it doesn't work
        whole = os.path.dirname(o.file) + "/.sending"
        shutil.copyfile(o.file, whole)              # the program may save again meanwhile
        size = os.stat(whole).st_size
        try:
            old = {e[0]: e for e in (yield from self.server.list(folder))}.get(name)
            if old and tuple(old[2:]) != o.there:
                if dialog("FTP", wrapped(f"{name} was changed on the server while it was open here:\n{size_text(old[2] or 0)}{date(old[3])}. Replace it by yours?"),
                          ("Replace", "Not now")) != "Replace":
                    raise Stop
            yield from self.tried(lambda again: self.server.put(whole, size, o.path, self.progress(name, size, "Sending")), name)
            o.sent = now
            entries = yield from self.server.list(folder)
            o.there = next((tuple(e[2:]) for e in entries if e[0] == name), None)
            if self.sides[THERE].folder == folder:
                self.sides[THERE].show(folder, entries, [e[0] for e in self.sides[THERE].chosen()])
            self.say(f"{name} is saved on the server", "green")
        except Stop:
            self.say(f"{name[:30]} is NOT on the server. Save it again to send it", "red")
        except Trouble as e:
            raise Trouble(f"Not on the server: {name}: {e}.\nIt is still open here: save it again to send it", e.again)
        finally:
            if os.path.exists(whole):
                os.remove(whole)

    def may_close(self):
        waits = [os.path.basename(o.path) for o in self.opened if o.waits()]
        still = [os.path.basename(o.path) for o in self.opened if planpi.running(o.pid)]
        if waits:
            text = f"Your changes are not on the server: {', '.join(waits)[:200]}. They would be lost."
        elif still:
            text = f"Still open in another window: {', '.join(still)[:200]}. What you save there doesn't go to the server any more when this window is closed."
        else:
            return True
        return dialog("FTP", wrapped(text), ("Close anyway", "Go on")) == "Close anyway"

    # ---- other changes ----
    def new_name(self, title, text, start=""):
        while True:
            name = dialog(title, text, ("OK", "Cancel"), start)
            if name is None or not name.strip():
                return None
            if usable(name.strip()):
                return name.strip()
            text = "A name can't have a / in it:"

    def do(self, side, action):
        s = self.sides[side]
        if side == THERE and not self.account:
            return self.say("Connect to a server first", "red")
        chosen, folder = s.chosen(), s.folder
        if action == "Up":
            self.up(side)
        elif action == "Look again":
            self.look(side, folder)
        elif action == "Copy to the other side":
            self.copy(side, chosen)
        elif action in ("Open", "Edit"):
            if len(chosen) != 1:
                return self.say("Select one file first", "red")
            self.open_in(side, chosen[0], action == "Edit")
        elif action == "Select all":
            s.w[s.name + " files"].set(selected=" ".join(str(i) for i, e in enumerate(s.entries) if e[0] != ".."))
        elif action == "New folder":
            name = self.new_name("New folder", f"Name of the new folder {'on the server' if side else 'here'}:")
            if name:
                self.change(side, "making a folder", "mkdir", [join(folder, name)], [name])
        elif action == "Rename":
            if len(chosen) != 1:
                return self.say("Select one file or folder first", "red")
            name = self.new_name("Rename", f"New name for {chosen[0][0][:40]}:", chosen[0][0])
            if name and name != chosen[0][0]:
                if any(e[0] == name for e in s.entries):
                    return self.alert(f"There is a {name} already")
                self.change(side, "renaming", "rename", [join(folder, chosen[0][0]), join(folder, name)], [name])
        elif action == "Delete":
            if not chosen:
                return self.say("Select something first", "red")
            names = "\n".join("    " + e[0][:50] for e in chosen[:8]) + (f"\n    and {len(chosen) - 8} more" if len(chosen) > 8 else "")
            where = f"ON THE SERVER {self.account['host'][:30]}" if side else "in Plan Π"
            if dialog("Delete", f"Delete for good, {where}?\n{names}", ("Delete", "Cancel")) == "Delete":
                if side == HERE:
                    self.change(side, "deleting", "delete", [join(folder, e[0]) for e in chosen], [])
                else:
                    self.begin("deleting", self.delete_there(chosen, folder))

    def change(self, side, name, what, args, select):
        folder = self.sides[side].folder
        if side == HERE:
            try:
                if what == "mkdir":
                    os.mkdir(*args)
                elif what == "rename":
                    os.rename(*args)
                else:
                    for path in args:
                        shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
            except OSError as e:
                self.alert("Only the administrator may do that" if e.errno in (EACCES, EPERM) else REASONS.get(e.errno, str(e)))
            return self.look_here(folder, select)

        def there():
            yield from getattr(self.server, what)(*args)
            yield from self.look_there(folder, select)
        self.begin(name, there())

    def delete_there(self, entries, folder):
        for e in entries:
            yield from self.remove(e, folder, 0)
        self.say("Deleted", "green")
        self.name = "looking at the server's folder"
        yield from self.look_there(folder)

    def remove(self, entry, folder, deep):
        name, kind = entry[:2]
        path = join(folder, name)
        if deep > MOST_DEEP:
            raise Trouble("These folders are too deep")
        self.say(f"Deleting {name[:50]}")
        if kind != "folder":
            yield from self.server.delete(path)
            return
        if not (isinstance(self.server, Sftp) and self.server.is_link(path)):      # of a link, only the link itself goes
            for e in (yield from self.server.list(path)):
                yield from self.remove(e, path, deep + 1)
        yield from self.server.rmdir(path)

    # ---- the user ----
    def event(self, e):
        name, kind = e.name, e.kind
        side = "ab".find(name[0]) if name[:2] in ("a ", "b ") else -1
        if kind == "resize":
            self.place()
        elif kind == "click" and name == "connect" or kind == "enter" and name in ("host", "user", "password"):
            if self.task and not self.account:
                self.stop()
            elif self.account and kind == "click":
                self.drop_task()
                self.disconnect()
            elif not self.account:
                self.begin("connecting", self.connect())
        elif kind == "menu" and name == "kind":
            self.kind = KINDS[e.values[0]][0]
            self.w["kind"].text = KINDS[e.values[0]][1]
            if not self.account:
                self.state("SFTP asks for the password itself, in a window" if self.kind == "sftp" else "Not connected")
        elif kind == "menu" and name == "servers" and e.values[0] < len(self.menu):
            do, which = self.menu[e.values[0]]
            if do == "forget":
                if dialog("FTP", f"Forget {which}?", ("Forget", "Cancel")) == "Forget":
                    os.remove(f"{SERVERS}/{which}")
                    self.offer()
            elif self.account or self.task:
                self.say("Disconnect first", "red")
            else:
                self.fill(which)
        elif kind == "click" and name == "stop":
            self.stop()
        elif kind == "click" and name in ("send", "get"):
            side = HERE if name == "send" else THERE
            self.copy(side, self.sides[side].chosen())
        elif side >= 0:
            s, self.last = self.sides[side], side
            if kind == "click":
                self.do(side, name[2:])
            elif kind == "menu":
                self.do(side, MENU[e.values[0]])
            elif kind == "open" and 0 <= e.values[0] < len(s.entries):
                self.open(side, s.entries[e.values[0]])
            elif kind == "head" and s.folder:
                s.backwards = s.sort_by == e.values[0] and not s.backwards
                s.sort_by = e.values[0]
                s.show(s.folder, [x for x in s.entries if x[0] != ".."], [x[0] for x in s.chosen()])
            elif kind == "enter" and name.endswith("folder") and s.folder:
                to = os.path.normpath("/" + s.w[name].text.strip()).replace("//", "/")
                self.look(side, to)
        elif kind == "key" and e.values[0] in (8, planpi.DELETE):
            self.do(self.last, "Up" if e.values[0] == 8 else "Delete")

    def run(self):
        window = planpi.Watch(self.w.folder)
        while True:
            window.look()
            watches = [window] + ([self.server.watch] if self.server and self.server.watch else [])
            for watch in watches[1:]:
                watch.look()
            if not planpi.changes(self.w.folder):
                return
            for e in self.w.poll():
                if e.kind == "close":
                    if self.task and self.account and self.name in ("sending files", "getting files"):
                        if dialog("FTP", f"It is {self.name}. Stop that?", ("Stop", "Go on")) != "Stop":
                            continue
                    if not self.may_close():
                        continue
                    self.w.close()
                    return
                self.event(e)
            here = self.sides[HERE].folder
            if not self.task and planpi.changes(here) != self.seen_here:
                if not self.look_here(here, [e[0] for e in self.sides[HERE].chosen()]):
                    self.look_here("/home")
            if not self.task:
                self.look_opened()
            if self.task and self.step():
                continue
            if self.server and self.account and not self.task and not self.server.alive():
                self.disconnect()
                self.state("The connection has ended", "red")
            poll = select.poll()
            for watch in watches:
                poll.register(watch, select.POLLIN)
            poll.poll(300 if self.task else 1000)

    def end(self):
        self.drop_task()
        if self.server:
            self.server.close()
        shutil.rmtree(FOLDER, ignore_errors=True)
        for o in self.opened:
            if not planpi.running(o.pid):           # the others can still save their copy somewhere else
                shutil.rmtree(os.path.dirname(o.file), ignore_errors=True)
        try:
            os.rmdir(COPIES)
        except OSError:
            pass


def date(when):
    return time.strftime(", %d.%m.%Y %H:%M", time.localtime(when)) if when else ""


if __name__ == "__main__":
    if "--help" in sys.argv:
        sys.exit(print(__doc__))
    program = Program()
    try:
        program.run()
    except FileNotFoundError as e:                  # the window was removed
        if "/windows/" not in str(e):
            raise
    finally:
        program.end()
