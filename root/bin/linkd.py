"""linkd: windows on other machines with Plan Π. "machine on" starts it; "machine" says more.

Programs here that are in a space such as on-NAME make their windows in /far/NAME/windows. This program keeps the
same folders in /windows of that machine, and brings back what the user does there. For machines that may have windows
here, it is the other side of that.

Only the addresses in /machines may connect: others are cut off before they are sent anything. Then both sides show
that they know the machine's key, and everything is encrypted (TLS 1.3). The program runs with the limits in
/limits/bin/linkd.py, in user mode: all it can change are /far, its own windows, and /clipboard.

What is sent: 4 bytes with the length of the rest, a line of JSON, and for some data after it. "do" is one of

  from the programs' side:  folder path; set path n set gone text (+ the text); file path at new last (+ data);
                            remove path; clip (+ text); apps names; started number wrong
  from the windows' side:   set path ack set gone text (+ the text); event window (+ lines); closed window; clip (+ text);
                            start number program
  from both:                hello version me starts stats moves; here; look; stats (+ text); move number at size (+ data);
                            moved number wrong

"start" asks for a program there. This program can't start any: it writes it into /far/NAME/asked, for /bin/startd.py.

"move" brings a piece of a program that is to go on there (lib/moving.py): a file in /far/NAME/leaving here, and in
/far/NAME/arriving there, where startd makes a program of it, if the file of this machine there says "may move here: yes".
"moved" says whether that was done.

"look" asks for what the other machine is doing, and "stats" is its /proc/stats, or why not. It is only asked when a program
here writes into /far/NAME/look, and only told if the file of the machine that asks says "stats: yes".

Both sides may change the same file. Changes are sent as single properties, each from the programs' side with a number n.
The windows' side says up to which one it knows (ack), so that an older value never replaces a newer one: then both have
what the windows' side got last."""
import os
import re
import select
import shutil
import sys
import time
from binascii import crc32
from errno import EINPROGRESS

import _tls
import planpi
import machine_files as machines
import settings
import ujson
from planpi import changes
from machine_files import FAR, ROOT, log
from socket import SO_ERROR, SOL_SOCKET, socket
from window import build, parse

WINDOWS, VERSION, ENOSPC = "/windows", 1, 28
ME = os.urandom(12).hex()                           # who hears this from another machine is talking to itself
BLOCK, ENOUGH = 16384, 65536                        # of a file; what may wait to be sent before more is made
MAX_MESSAGE, MAX_WAITING = 1500000, 4000000
MAX_WINDOWS, MAX_PARTS, MAX_FILES = 24, 4000, 24 << 20      # that one machine can have here; the last one: bytes
HANDSHAKE_TIME, HERE_TIME, GONE_TIME, AGAIN_TIME = 15, 5, 20, 4     # seconds
MAX_UNKNOWN = 4                                     # connections that haven't shown a key yet
PASTE_TIME = 5                                      # so long after a key or click, a program there may change our clipboard
MAX_CLIPBOARD = 262144
OWN = "pid", "space", "machine", "desktop"                     # properties that mean something on one machine only
PIECE, MAX_MOVING = 32768, 96 << 20                  # of a program that moves
LOOK_TIME, MAX_STATS = 3, 2000                      # an answer that hasn't come after so long is asked for again
_property = re.compile(r"[a-z_]+$")
_number, _line = re.compile(r"[0-9a-f]{8}$"), re.compile(r"([0-9a-f]{8}) (.*)$")


_stats = re.compile(r"[a-z ]{1,20}: [0-9]{1,10}(\.[0-9][0-9])?$|wrong: [ -~]{1,80}$")


class Broken(Exception):
    """The connection can't go on; the text says why."""


def now():
    return time.ticks_ms() // 1000


def read(path):
    try:
        with open(path) as f:
            return f.read()
    except (OSError, UnicodeError):
        return None


def delete(path):
    for _ in range(20):                             # its program, or the desktop, may write there just now
        shutil.rmtree(path, ignore_errors=True)
        if not os.path.exists(path):
            break


def lines(path):
    """[(number, text)]: what has been written into a file for this program, which empties it."""
    if not changes(path):
        return []
    try:
        found = [_line.match(line) for line in (planpi.take(path) or "").split("\n")]
    except (OSError, UnicodeError):
        return []
    return [(m.group(1), m.group(2)) for m in found if m]


def difference(old, new):
    """(what is set now, what is gone) between two dictionaries of properties."""
    return {k: v for k, v in new.items() if old.get(k) != v and k not in OWN}, [k for k in old if k not in new and k not in OWN]


class Link:
    """A connection to another machine, over which it has shown the key."""

    def __init__(self, s, tls, name):
        self.s, self.tls, self.name = s, tls, name
        self.ready = False
        self.got, self.out, self.waiting = b"", [], 0       # out: pieces to send, together so many bytes
        self.begun = self.heard = self.said = now()
        self.met = False                            # the other one has said hello
        self.counts = False                         # it can tell what it is doing: 0.38 and earlier can't
        self.look, self.look_seen, self.asked_at = False, 0, None      # it has asked; what is in /far/NAME/look; when we have
        self.moves = False                          # programs can move there, or here, if that is allowed
        self.leaving, self.sent = [], set()         # [number, file, size, how much of it is sent]; those without an answer
        self.arrival = None                         # [number, size, how much of it is there]
        self.starts = False                         # it knows about starting programs: 0.18 and earlier don't

    def send(self, message, data=b""):
        head = ujson.dumps(message).encode() + b"\n"
        self.out.append(memoryview((len(head) + len(data)).to_bytes(4, "big") + head + data))
        self.waiting += 4 + len(head) + len(data)
        if self.waiting > MAX_WAITING:
            raise Broken("it doesn't take what is sent")

    def flush(self):
        while self.out:
            n = self.tls.send(self.out[0])
            if n is None:
                return
            self.waiting -= n
            self.said = now()
            if n == len(self.out[0]):
                self.out.pop(0)
            else:
                self.out[0] = self.out[0][n:]

    def messages(self):
        """What has arrived: (message, data)."""
        for _ in range(16):
            data = self.tls.recv(32768)
            if data is None:
                break
            if not data:
                raise Broken("it has closed the connection")
            self.heard = now()
            self.got += data
            while len(self.got) >= 4:
                size = int.from_bytes(self.got[:4], "big")
                if size > MAX_MESSAGE:
                    raise Broken("a message is too long")
                if len(self.got) < 4 + size:
                    break
                message, self.got = self.got[4:4 + size], self.got[4 + size:]
                head, _, rest = message.partition(b"\n")
                head = ujson.loads(head)
                if not isinstance(head, dict):
                    raise ValueError("message")
                yield head, rest

    def step(self):
        """Does what can be done now."""
        if not self.ready:
            if not self.tls.handshake():
                if now() - self.begun > HANDSHAKE_TIME:
                    raise Broken("it doesn't answer")
                return
            self.ready = True
            self.opened()
            self.send({"do": "hello", "version": VERSION, "me": ME, "starts": True, "stats": True, "moves": True})
        for message, data in self.messages():
            what = message["do"]
            if not self.met:
                if what != "hello" or message["version"] != VERSION:
                    raise Broken("it has another version of Plan Π")
                if message.get("me") == ME:
                    if isinstance(self, Here):
                        return                      # the other end of it says so, and closes
                    raise Broken(f"port {self.far.machine.port} there leads to this machine itself; the other one has another port")
                self.met, self.starts = True, message.get("starts") is True
                self.counts = message.get("stats") is True
                self.greeted()
                os.makedirs(f"{FAR}/{self.name}", exist_ok=True)
                self.moves = message.get("moves") is True
                if self.moves:
                    planpi.replace(f"{FAR}/{self.name}/moves", None, "yes\n")
            elif what == "move":
                self.arrives(message["number"], message["at"], message["size"], data)
            elif what == "moved":
                self.moved(message["number"], message["wrong"])
            elif what == "look":
                self.look = True                    # however often: it is told once in each round
            elif what == "stats":
                self.told(data)
            elif what != "here":
                self.take(what, message, data)
        if self.met:
            self.exchange()
            if self.moves:
                self.move()
            self.work()
        if now() - self.heard > GONE_TIME:
            raise Broken("nothing comes from it any more")
        if now() - self.said >= HERE_TIME and not self.out:
            self.send({"do": "here"})
        self.flush()

    # ---- what the machines are doing, for /apps/stats.py ----
    def exchange(self):
        if self.look and self.waiting < ENOUGH:
            self.look = False
            text = None
            if self.name in self.server.known and self.server.known[self.name].stats:
                text = read("/proc/stats") or "wrong: it can't be read there\n"
            self.send({"do": "stats"}, (text or "wrong: not allowed there\n").encode())
        if self.counts and (self.asked_at is None or now() - self.asked_at > LOOK_TIME):
            seen = changes(f"{FAR}/{self.name}/look")
            if seen != self.look_seen:
                self.look_seen = seen
                if seen:
                    self.asked_at = now()
                    self.send({"do": "look"})

    def told(self, data):
        if self.asked_at is None:
            return                                  # nobody has asked
        self.asked_at = None
        text = data.decode()
        if len(text) > MAX_STATS or text[-1:] != "\n" or not all(_stats.match(line) for line in text[:-1].split("\n")):
            raise ValueError("stats")
        planpi.replace(f"{FAR}/{self.name}/stats", None, text)

    # ---- programs that go on somewhere else ----
    def move(self):
        far = f"{FAR}/{self.name}"
        for number, _ in lines(far + "/leave"):
            try:
                self.leaving.append([number, f"{far}/leaving/{number}", os.stat(f"{far}/leaving/{number}").st_size, 0])
                self.sent.add(number)
            except OSError:
                pass                                # it doesn't want to any more
        while self.leaving and self.waiting < ENOUGH:
            number, file, size, at = leaving = self.leaving[0]
            try:
                with open(file, "rb") as f:
                    f.seek(at)
                    data = f.read(PIECE)
            except OSError:
                data = b""
            if data:
                self.send({"do": "move", "number": number, "at": at, "size": size}, data)
                leaving[3] += len(data)
            if not data or leaving[3] >= size:
                self.leaving.pop(0)
        for number, wrong in lines(far + "/settled"):
            self.send({"do": "moved", "number": number, "wrong": wrong})
            if not self.arrival:
                self.empty("arriving")

    def empty(self, folder):
        try:
            os.rmdir(f"{FAR}/{self.name}/{folder}")
        except OSError:
            pass                                    # there is something in it, or it isn't there

    def arrives(self, number, at, size, data):
        if not isinstance(number, str) or not _number.match(number) or not isinstance(at, int) or not isinstance(size, int) or not data or not 0 <= at <= size - len(data):
            raise ValueError("move")
        folder = f"{FAR}/{self.name}/arriving"
        if not at:
            known = self.server.known.get(self.name)
            wrong = ("programs may not be moved there. It can be allowed on that machine: Machines, " + (known.name if known else "this one") + ", Change" if not known or not known.moves
                     else "the program is too large" if size > MAX_MOVING else "")
            self.arrival = None if wrong else [number, size, 0]
            delete(folder)
            if wrong:
                log(f"{self.name}: wanted to move a program here: {wrong[:40]}")
                return self.send({"do": "moved", "number": number, "wrong": wrong})
            os.mkdir(folder)
        if not self.arrival or self.arrival[0] != number:
            return                                  # it has been refused, and the other side doesn't know yet
        if self.arrival[1:] != [size, at]:
            raise ValueError("move")
        try:
            with open(f"{folder}/{number}", "ab") as f:
                f.write(data)
        except (OSError, MemoryError):
            self.arrival = None
            delete(folder)
            return self.send({"do": "moved", "number": number, "wrong": "there is no room for it"})
        self.arrival[2] += len(data)
        if self.arrival[2] == size:
            self.arrival = None
            planpi.append(f"{FAR}/{self.name}/arrived", f"{number} go\n")

    def moved(self, number, wrong):
        if number not in self.sent or not isinstance(wrong, str):
            return                                  # nobody has asked
        self.sent.discard(number)
        self.leaving = [x for x in self.leaving if x[0] != number]
        file = f"{FAR}/{self.name}/moved"
        if changes(file) and os.stat(file).st_size > 4000:
            os.remove(file)
        planpi.append(file, f"{number} {''.join(c if c >= ' ' else ' ' for c in wrong[:200])}\n")

    def lost(self):
        """The connection has ended."""
        for number in list(self.sent):
            try:
                self.moved(number, "the connection was lost; if it runs there all the same, there are two now")
            except OSError:
                pass
        if self.arrival:
            delete(f"{FAR}/{self.name}/arriving")
        self.empty("arriving")
        self.empty("leaving")

    def close(self):
        self.tls.close()

    def opened(self): pass
    def greeted(self): pass
    def ended(self): pass


# ---- the side of the programs ----
class There(Link):
    """Sends the windows in /far/NAME/windows to that machine."""

    def __init__(self, far, s, tls):
        super().__init__(s, tls, far.name)
        self.far, self.folder = far, f"{FAR}/{far.name}/windows"
        self.clipboard = f"{FAR}/{far.name}/clipboard"
        self.known = {}                             # path of a part: its properties and text, as the other side knows them
        self.stamps = {}                            # path: changes() when it was last sent
        self.inside = {}                            # path: (names of its files, names of its parts)
        self.files = {}                             # path of a file: (size, checksums of its blocks)
        self.number, self.written = 0, {}           # path: {property: number of our last change}; "": the text
        self.walk, self.seen = None, -1
        self.clip, self.clip_seen = None, 0

    def greeted(self):
        self.far.is_connected(self)
        self.clip_seen = changes(self.clipboard)
        self.asked, self.answers = [], f"{FAR}/{self.name}/started"
        self.tell_starts()

    def tell_starts(self):
        if self.starts:
            self.send({"do": "apps", "names": self.far.machine.starts})

    def work(self):
        """Sends what has changed, but not more than fits: what changes meanwhile is sent once, as it is then."""
        seen = changes(self.clipboard)
        if seen != self.clip_seen:
            self.clip_seen = seen
            text = read(self.clipboard)
            if text is not None and text != self.clip and len(text) <= MAX_CLIPBOARD // 4:
                self.clip = text
                self.send({"do": "clip"}, text.encode())
        for number, wrong in lines(self.answers):
            self.send({"do": "started", "number": number, "wrong": wrong})
        while self.waiting < ENOUGH:
            if self.walk is None:
                seen = changes(self.folder)
                if seen == self.seen:
                    return
                self.seen = seen
                self.walk = self.windows()
            message = next(self.walk, None)
            if message is None:
                self.walk = None
            else:
                self.send(*message)

    def windows(self):
        try:
            names = [e[0] for e in os.ilistdir(self.folder) if e[1] & 0x4000 and e[0][0] != "."]
        except OSError:
            names = []
        for path in [p for p in self.inside if "/" not in p and p not in names]:
            self.forget(path)
            yield {"do": "remove", "path": path}, b""
        for name in names:
            if name in self.inside or changes(f"{self.folder}/{name}/contents"):
                yield from self.part(name)

    def part(self, path):
        folder = f"{self.folder}/{path}"
        seen = changes(folder)
        if seen == self.stamps.get(path):
            return
        try:
            entries = [e for e in os.ilistdir(folder) if e[0][0] != "."]
        except OSError:
            return                                  # deleted: the folder that it was in has changed, too
        self.stamps[path] = seen
        files = [e[0] for e in entries if not e[1] & 0x4000 and e[0] not in ("contents", "events")]
        parts = [e[0] for e in entries if e[1] & 0x4000]
        window = "/" not in path
        if path not in self.inside:
            yield {"do": "folder", "path": path}, b""
        for name in sum(self.inside.get(path, ((), ())), ()):
            if name not in files and name not in parts:
                self.forget(f"{path}/{name}")
                yield {"do": "remove", "path": f"{path}/{name}"}, b""
        self.inside[path] = tuple(files), tuple(parts)
        if window:
            yield from self.contents(path)          # its size, before what is in it
        for name in files:
            yield from self.file(f"{path}/{name}")
        if not window:
            yield from self.contents(path)          # after the pictures that it may name
        for name in parts:
            yield from self.part(f"{path}/{name}")

    def forget(self, path):
        for among in self.known, self.stamps, self.inside, self.files, self.written:
            for p in [p for p in among if p == path or p.startswith(path + "/")]:
                del among[p]

    def contents(self, path):
        text = read(f"{self.folder}/{path}/contents")
        if text is None:
            return
        properties, text = parse(text)
        old, old_text = self.known.get(path, ({}, ""))
        put, gone = difference(old, properties)
        if not put and not gone and text == old_text:
            return
        self.number += 1
        written = self.written.setdefault(path, {})
        for name in list(put) + gone + ([""] if text != old_text else []):
            written[name] = self.number
        self.known[path] = properties, text
        yield ({"do": "set", "path": path, "n": self.number, "set": put, "gone": gone, "text": text != old_text},
               text.encode() if text != old_text else b"")

    def file(self, path):
        """All of a new file, else the blocks that are different now."""
        full = f"{self.folder}/{path}"
        seen = changes(full)
        if not seen or seen == self.stamps.get(path):
            return
        try:
            size = os.stat(full).st_size
            if not size or size > MAX_FILES:
                return                              # empty: about to be written
            old_size, old = self.files.get(path, (None, ()))
            new, sums = size != old_size, []
            with open(full, "rb") as f:
                for at in range(0, size, BLOCK):
                    data = f.read(BLOCK)
                    if len(data) != min(BLOCK, size - at):
                        self.files.pop(path, None)
                        return                      # it is being changed: it comes again
                    sums.append(crc32(data))
                    if new or sums[-1] != old[at // BLOCK]:
                        yield {"do": "file", "path": path, "at": at, "new": new, "last": at + BLOCK >= size}, data
            self.files[path] = size, sums
            self.stamps[path] = seen
        except OSError:
            self.files.pop(path, None)

    def take(self, what, message, data):
        if what == "set":
            self.changed(message["path"], message, data)
        elif what == "event":
            self.event(message["window"], data.decode())
        elif what == "closed":
            if message["window"] in self.inside:
                delete(f"{self.folder}/{message['window']}")
        elif what == "clip":
            self.clip = data.decode()
            planpi.replace(self.clipboard, None, self.clip)
            self.clip_seen = changes(self.clipboard)
        elif what == "start":
            self.start(message["number"], message["program"])

    def start(self, number, program):
        """It wants a program here. startd looks once more whether it may."""
        if not isinstance(program, str) or not _number.match(number):
            raise ValueError("start")
        if program not in self.far.machine.starts:
            log(f"{self.name}: wanted to start something that isn't allowed")
            wrong = "that program isn't allowed there"
        elif len(self.asked) == 5 and now() - self.asked[0] < 10:
            wrong = "that was too fast: try again in a moment"
        else:
            self.asked = self.asked[-4:] + [now()]
            planpi.append(f"{FAR}/{self.name}/asked", f"{number} {program}\n")
            return
        self.send({"do": "started", "number": number, "wrong": wrong})

    def changed(self, path, message, data):
        """The user has moved a window, typed in a field, ..."""
        if path not in self.known:
            return                                  # not there any more
        file, written = f"{self.folder}/{path}/contents", self.written.get(path, {})
        put = {k: v for k, v in message["set"].items() if _property.match(k) and k not in OWN and written.get(k, 0) <= message["ack"]}
        gone = [k for k in message["gone"] if k not in OWN and written.get(k, 0) <= message["ack"]]
        text = data.decode() if message["text"] and written.get("", 0) <= message["ack"] else None
        while True:
            old = read(file)
            if old is None:
                return
            properties, body = parse(old)
            known, known_text = self.known[path]
            # what the program has changed since, and we haven't sent yet, is newer
            mine = {k for k in list(put) + gone if properties.get(k) != known.get(k)}
            for k, v in put.items():
                if k not in mine:
                    properties[k] = v
            for k in gone:
                if k not in mine:
                    properties.pop(k, None)
            take_text = text is not None and body == known_text
            try:
                if not planpi.replace(file, old, build(properties, text if take_text else body)):
                    continue
            except OSError:
                return
            known = dict(known)
            for k, v in put.items():
                if k not in mine:
                    known[k] = v
            for k in gone:
                if k not in mine:
                    known.pop(k, None)
            self.known[path] = known, text if take_text else known_text
            return

    def event(self, window, lines):
        folder = f"{self.folder}/{window}"
        if window not in self.inside or not changes(folder + "/contents"):
            return
        before = read(folder + "/events") or ""
        if "close\n" in lines and "close\n" in before:
            log(f"{self.name}: {window} was closed, but its program doesn't answer")
            return delete(folder)                   # as the desktop does with a program here
        if len(before) < 65536:
            try:
                planpi.append(folder + "/events", lines)
            except OSError:
                pass

    def ended(self):
        self.far.is_lost(now() - self.begun if self.met else 60)


def clear(name, *files):
    """Deletes these in /far/NAME, and that, if nothing is left in it."""
    for file in files:
        try:
            os.remove(f"{FAR}/{name}/{file}")
        except OSError:
            pass
    try:
        os.rmdir(f"{FAR}/{name}")
    except OSError:
        pass


class Far:
    """A machine that programs here can have windows on. Without a connection, the windows wait for the next one."""

    def __init__(self, machine):
        self.machine, self.name = machine, machine.name
        self.folder = f"{FAR}/{self.name}"
        self.link = self.s = None                   # s: while it is connecting
        self.next = self.since = now()
        self.pause = AGAIN_TIME
        self.why = ""
        self.clear()
        os.makedirs(self.folder, exist_ok=True)
        self.say("connecting")

    def say(self, text):
        if text != self.why:
            self.why = text
            try:
                planpi.replace(self.folder + "/state", None, text + "\n")
            except OSError:
                pass

    def is_connected(self, link):
        if not os.path.isdir(self.folder + "/windows"):
            os.mkdir(self.folder + "/windows")
        self.say("connected")
        log(f"{self.name}: connected, for windows there")

    def is_lost(self, lasted):
        self.link = None
        self.pause = AGAIN_TIME if lasted > 30 else min(2 * self.pause, 60)     # it may end each time for the same reason
        self.next = now() + self.pause

    def windows(self):
        try:
            return [e[0] for e in os.ilistdir(self.folder + "/windows") if e[1] & 0x4000]
        except OSError:
            return []

    def tidy(self):
        """Once a second: windows of programs that have ended go; and without a connection, there is no place for new ones."""
        for name in self.windows():
            path = f"{self.folder}/windows/{name}"
            pid = parse(read(path + "/contents") or "")[0].get("pid", "")
            if pid.isdigit() and not planpi.running(int(pid)):
                delete(path)
        if not (self.link and self.link.met) and os.path.isdir(self.folder + "/windows") and not self.windows():
            delete(self.folder + "/windows")

    def connect(self, server):
        """Begins a connection, or goes on with it."""
        try:
            if not self.s:
                if self.link or now() < self.next:
                    return
                self.s, self.since = socket(), now()
                self.s.settimeout(0)
                try:
                    self.s.connect((self.machine.address.partition("/")[0], self.machine.port))
                except OSError as e:
                    if e.errno != EINPROGRESS:
                        raise
            poll = select.poll()
            poll.register(self.s, select.POLLOUT)
            if not poll.poll(0):
                if now() - self.since > HANDSHAKE_TIME:
                    raise OSError("it doesn't answer")
                return
            if self.s.getsockopt(SOL_SOCKET, SO_ERROR):
                raise OSError("nothing answers at this address and port")
            s, self.s = self.s, None
            self.link = There(self, s, _tls.meet(s, (self.machine.secret(),), False))
            server.links.append(self.link)
        except OSError as e:
            if self.s:
                self.s.close()
                self.s = None
            self.next = now() + AGAIN_TIME
            self.say(f"not connected: {e.args[-1] if e.args else e}")

    def close(self):
        if self.s:
            self.s.close()
        self.clear()

    def clear(self):
        """All but what belongs to the other direction, see Here."""
        delete(self.folder + "/windows")
        delete(self.folder + "/requests")
        clear(self.name, "state", "clipboard", "asked", "started", "look", "stats")


# ---- the side of the windows ----
class Shown:
    """A window here of a program on the other machine."""

    def __init__(self, folder):
        self.folder, self.seen = folder, 0
        self.known, self.stamps, self.acks = {}, {}, {}     # by the path of the part


class Here(Link):
    """Shows windows of another machine's programs. Nothing that it sends is believed."""

    def __init__(self, s, tls, ip):
        super().__init__(s, tls, None)
        self.ip = ip
        self.shown, self.sizes = {}, {}             # windows by their names there; sizes of files by path
        self.parts = 0
        self.touched, self.clip = -1000, None       # when the user last did something in one of them
        self.wanted = set()                         # programs that it was asked to start

    def opened(self):
        who = self.tls.who()
        for m in (machines.load(n) for n in machines.names()):
            if m.here and m.secret()[0] == who:
                if not m.is_at(self.ip):
                    raise Broken(f"the key of {m.name}, but not its address")
                self.name = m.name
                return
        raise Broken("this machine may not have windows here")

    def greeted(self):
        self.server.replace(self)                   # not before: it may be this machine itself
        log(f"{self.name}: connected from {self.ip}, for windows here")
        clear(self.name, "apps", "start", "answers")

    def programs(self, names):
        """What may be started there."""
        names = [n for n in names if isinstance(n, str) and machines.PROGRAM.match(n) and len(n) < 100][:100]
        os.makedirs(f"{FAR}/{self.name}", exist_ok=True)
        planpi.replace(f"{FAR}/{self.name}/apps", None, "".join(n + "\n" for n in names))

    def started(self, number, wrong):
        if not isinstance(number, str) or not isinstance(wrong, str):
            raise ValueError("started")
        if number not in self.wanted:
            return                                  # nobody has asked
        self.wanted.discard(number)
        wrong = "".join(c if c >= " " else " " for c in wrong[:150])
        file = f"{FAR}/{self.name}/answers"
        if changes(file) and os.stat(file).st_size > 4000:
            os.remove(file)
        planpi.append(file, f"{number} {wrong}\n")

    def place(self, path):
        """(the window, the real path) of a part or file: always inside a window of this connection."""
        if not isinstance(path, str):
            raise ValueError("path")
        words = path.split("/")
        if len(words) > 10 or any(not w or w[0] == "." or len(w.encode()) > 255 or any(c < " " or c == "\x7f" for c in w) for w in words):
            raise ValueError("path")
        window = self.shown.get(words[0])
        real = "/".join([window.folder] + words[1:]) if window else None
        if real and len(real.encode()) > 240:
            raise ValueError("path")
        return window, real

    def take(self, what, message, data):
        if what == "clip":
            return self.copied(data)
        if what == "apps":
            return self.programs(message["names"])
        if what == "started":
            return self.started(message["number"], message["wrong"])
        path = message["path"]
        window, real = self.place(path)
        if what == "folder" and "/" not in path:
            if not window:
                self.open(path)
        elif not window or not os.path.isdir(window.folder):
            return                                  # closed here: the other side will hear of it
        elif what == "folder":
            self.parts += 1
            if self.parts > MAX_PARTS:
                raise Broken("too many parts in its windows")
            if not os.path.isdir(real):
                os.mkdir(real)
        elif what == "set":
            self.set(window, real, path, message, data)
        elif what == "file":
            self.file(real, path, message, data)
        elif what == "remove":
            self.remove(real, path)

    def open(self, path):
        if len(self.shown) >= MAX_WINDOWS:
            raise Broken("too many windows")
        for number in range(1, 100):
            folder = f"{WINDOWS}/{path[:50]}" + (f" {number}" if number > 1 else "")
            try:
                os.mkdir(folder)
                break
            except FileExistsError:
                pass
        else:
            raise Broken("too many windows with this name")
        self.shown[path] = Shown(folder)

    def set(self, window, real, path, message, data):
        put, gone = message["set"], message["gone"]
        if not isinstance(put, dict) or not isinstance(gone, list) or not isinstance(message["n"], int):
            raise ValueError("set")
        for k, v in put.items():
            if not isinstance(k, str) or not isinstance(v, str) or not _property.match(k) or len(k) > 30 or "\n" in v:
                raise ValueError("property")
        put = {k: v for k, v in put.items() if k not in OWN}
        if put.get("kind") == "terminal":           # it would show the console of this machine
            put["kind"] = "box"
        if "/" not in path:
            put["machine"] = self.name              # for the title
        gone = [k for k in gone if k not in OWN]
        text = data.decode() if message["text"] else None
        while True:
            old = read(real + "/contents")
            properties, body = parse(old or "")
            known, known_text = window.known.get(path, ({}, ""))
            mine, mine_gone = difference(known, properties)     # by the desktop, and not told yet
            mine = {k: v for k, v in mine.items() if k not in put and k not in gone}
            mine_gone = [k for k in mine_gone if k not in put and k not in gone]
            mine_text = body != known_text and text is None
            properties.update(put)
            for k in gone:
                properties.pop(k, None)
            new = build(properties, body if text is None else text)
            if new == old or planpi.replace(real + "/contents", old, new):
                break
        if mine or mine_gone or mine_text:
            self.tell(window, path, mine, mine_gone, body if mine_text else None)
        window.known[path] = parse(new)
        window.stamps[path] = 0                     # looked at once more: the desktop may have been there again
        window.acks[path] = message["n"]

    def file(self, real, path, message, data):
        at = message["at"]
        name = path.rpartition("/")[2]
        if not isinstance(at, int) or at < 0 or "/" not in path or name in ("contents", "events"):
            raise ValueError("file")
        folder = os.path.dirname(real)
        if not os.path.isdir(folder):
            return
        new = message["new"]
        to = f"{folder}/.{name[:100]}" if new else real     # a new one is seen when all of it is there
        if new and not at:
            self.sizes[path] = 0
        if not new and at + len(data) > self.sizes.get(path, 0) or new and at != self.sizes.get(path):
            raise ValueError("file")
        if new:
            self.sizes[path] += len(data)
            if sum(self.sizes.values()) > MAX_FILES:
                raise Broken("too much in its files")
            with open(to, "ab" if at else "wb") as f:
                f.write(data)
            if message["last"]:
                os.replace(to, real)
        else:
            with open(to, "r+b") as f:
                f.seek(at)
                f.write(data)

    def remove(self, real, path):
        if "/" not in path:
            self.lose(path)
        elif os.path.isdir(real):
            delete(real)
        elif os.path.exists(real) and path.rpartition("/")[2] not in ("contents", "events"):
            os.remove(real)
        for p in [p for p in self.sizes if p == path or p.startswith(path + "/")]:
            del self.sizes[p]
        window = self.shown.get(path.partition("/")[0])
        for p in [p for p in window.known if p == path or p.startswith(path + "/")] if window else ():
            self.parts -= 1
            for among in window.known, window.stamps, window.acks:
                among.pop(p, None)

    def lose(self, path):
        """A window that is gone."""
        window = self.shown.pop(path)
        self.parts -= max(0, len(window.known) - 1)
        for p in [p for p in self.sizes if p.startswith(path + "/")]:
            del self.sizes[p]
        delete(window.folder)

    def tell(self, window, path, put, gone, text):
        self.send({"do": "set", "path": path, "ack": window.acks.get(path, 0), "set": put, "gone": gone, "text": text is not None},
                  b"" if text is None else text.encode())

    def work(self):
        """Tells what the user has done."""
        for number, program in lines(f"{FAR}/{self.name}/start"):
            if self.starts and len(self.wanted) < 20:
                self.wanted.add(number)
                self.send({"do": "start", "number": number, "program": program})
        for name, window in list(self.shown.items()):
            seen = changes(window.folder)
            if seen == window.seen:
                continue
            if not seen:                            # somebody has deleted it here
                self.lose(name)
                self.send({"do": "closed", "window": name})
                continue
            window.seen = seen
            try:
                events = planpi.take(window.folder + "/events") or ""        # first: what they are about is told before them
            except (OSError, UnicodeError):
                events = ""
            for path in list(window.known):
                real = window.folder + path[len(name):] + "/contents"
                stamp = changes(real)
                if not stamp or stamp == window.stamps.get(path):
                    continue
                window.stamps[path] = stamp
                text = read(real)
                if text is None:
                    continue
                properties, text = parse(text)
                old, old_text = window.known[path]
                put, gone = difference(old, properties)
                window.known[path] = properties, text
                if put or gone or text != old_text:
                    self.tell(window, path, put, gone, text if text != old_text else None)
            if events:
                self.touched = now()
                if any(self.pastes(window, name, line) for line in events.split("\n")):
                    self.paste()
                self.send({"do": "event", "window": name}, events.encode())

    # ---- the clipboard: the other machine gets it only when the user pastes there ----
    def pastes(self, window, name, line):
        words = line.split(" ", 2)
        if words[0] == "key":
            return words[1:] == ["22"]              # Ctrl+V
        if words[0] == "menu" and len(words) == 3 and words[1].isdigit():
            properties = window.known.get(f"{name}/{words[2]}", ({},))[0]
            labels = (properties.get("menu") or properties.get("drop") or "").split("|")
            return int(words[1]) < len(labels) and labels[int(words[1])].strip().lower() == "paste"
        return False

    def paste(self):
        text = read("/clipboard")
        if text is not None and text != self.clip and len(text) <= MAX_CLIPBOARD // 4:
            self.clip = text
            self.send({"do": "clip"}, text.encode())

    def copied(self, data):
        if now() - self.touched <= PASTE_TIME and len(data) <= MAX_CLIPBOARD:
            self.clip = data.decode()
            planpi.replace("/clipboard", None, self.clip)

    def ended(self):
        for name in list(self.shown):
            self.lose(name)
        if self.met:
            clear(self.name, "apps", "start", "answers")


# ---- everything together ----
class Server:
    def __init__(self):
        self.links, self.fars, self.refused, self.known = [], {}, {}, {}
        self.listener = self.keys = None
        self.watches = [planpi.Watch(p) for p in (ROOT, settings.FILE, WINDOWS, FAR)]
        self.seen = -1
        Link.server = self
        os.makedirs(FAR, exist_ok=True)
        for name in os.listdir(FAR):                # left over
            if os.path.isdir(f"{FAR}/{name}"):
                delete(f"{FAR}/{name}")

    def read_machines(self):
        """The files in /machines have changed."""
        known = self.known = {n: machines.load(n) for n in machines.names()}
        for name, far in list(self.fars.items()):
            if name in known and known[name].there and known[name].same_connection(far.machine):
                if known[name] != far.machine:
                    far.machine = known[name]
                    if far.link and far.link.met:
                        far.link.tell_starts()
            else:
                self.drop(far.link, "its settings have changed")
                far.close()
                del self.fars[name]
        for name, m in known.items():
            if m.there and name not in self.fars:
                self.fars[name] = Far(m)
        self.among = [m for m in known.values() if m.here]
        keys = tuple(m.secret() for m in self.among)
        if keys != self.keys or any(isinstance(x, Here) and not any(m.name == x.name and m.is_at(x.ip) for m in self.among) for x in self.links):
            self.keys = keys
            for x in self.links[:]:
                if isinstance(x, Here):
                    self.drop(x, "the settings have changed")
        if keys and not self.listener:
            self.listener = socket()
            self.listener.bind(("0.0.0.0", machines.PORT))
            self.listener.listen(4)
            self.listener.settimeout(0)
        elif not keys and self.listener:
            self.listener.close()
            self.listener = None

    def replace(self, link):
        """This machine has connected again: its old connection is dead."""
        for x in self.links[:]:
            if x is not link and isinstance(x, Here) and x.name == link.name:
                self.drop(x, "it has connected again")

    def drop(self, link, why):
        if link not in self.links:
            return
        self.links.remove(link)
        link.ended()
        if link.met and link.name:
            link.lost()
            clear(link.name, "look", "stats", "moves")      # if there is a second connection, it brings them again
        link.close()
        if link.name and link.met:
            log(f"{link.name}: connection ended: {why}")
        elif isinstance(link, Here):
            self.refuse(link.ip, why)
        if isinstance(link, There):
            link.far.say(f"not connected: {why}")

    def refuse(self, ip, why):
        if now() - self.refused.get(ip, -1000) > 60:    # once a minute, or somebody could fill the log
            if len(self.refused) > 200:
                self.refused.clear()
            self.refused[ip] = now()
            log(f"{ip} refused: {why}")

    def accept(self):
        try:
            s, (ip, _) = self.listener.accept()
        except OSError:
            return
        why = (None if any(m.is_at(ip) for m in self.among) else "not the address of a machine that may have windows here")
        if not why and sum(isinstance(x, Here) and not x.met for x in self.links) >= MAX_UNKNOWN:
            why = "too many connections"
        if why:
            s.close()
            return self.refuse(ip, why)
        s.settimeout(0)
        self.links.append(Here(s, _tls.meet(s, self.keys, True), ip))

    def step(self, link):
        try:
            link.step()
        except Broken as e:
            self.drop(link, str(e))
        except _tls.SSLError:
            self.drop(link, "the key is not the same on both machines" if not link.ready else "the encryption failed")
        except OSError as e:
            self.drop(link, "there is no room" if e.errno == ENOSPC else "the connection broke" if link.ready else "linkd isn't on there, or doesn't let this machine in")
        except MemoryError:
            self.drop(link, "out of memory")
        except (ValueError, KeyError, TypeError, AttributeError, IndexError, UnicodeError, RecursionError):
            self.drop(link, "it sent something strange")

    def run(self):
        looked = None
        while True:
            for w in self.watches:
                w.look()
            seen = changes(ROOT)
            if seen != self.seen:
                self.seen = seen
                self.read_machines()
            if now() != looked:
                looked = now()
                if settings.load().get("machines") != "on":
                    return
                for far in self.fars.values():
                    far.tidy()
            if self.listener:
                self.accept()
            for far in self.fars.values():
                far.connect(self)
            for link in self.links[:]:
                if link in self.links:
                    self.step(link)
            poll = select.poll()
            for w in self.watches:
                poll.register(w, select.POLLIN)
            if self.listener:
                poll.register(self.listener, select.POLLIN)
            for far in self.fars.values():
                if far.s:
                    poll.register(far.s, select.POLLOUT)
            for x in self.links:
                poll.register(x.tls if x.ready else x.s, select.POLLIN | (select.POLLOUT if x.out else 0))
            poll.poll(1000)

    def close(self):
        for link in self.links[:]:
            self.drop(link, "linkd was turned off")
        for far in self.fars.values():
            far.close()


def limited():
    """Whether the kernel limits this program."""
    try:
        os.listdir("/limits")
        return False
    except PermissionError:
        return True


if __name__ == "__main__":
    if "--help" in sys.argv:
        sys.exit(print(__doc__))
    if not limited():
        sys.exit("linkd: it needs its limits, /limits/bin/linkd.py")
    if settings.load().get("machines") != "on":
        sys.exit('linkd: it is turned off. "machine on" starts it.')
    server = Server()
    try:
        server.run()
    finally:
        server.close()
