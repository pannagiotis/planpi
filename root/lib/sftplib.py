"""Files of another computer over ssh: the client's side of SFTP, version 3 (draft-ietf-secsh-filexfer-02).

Only the chosen folder: links that lead out of it aren't followed. Nothing is changed there, unless SFTP is told that this
is wanted. A change is asked for once: if the connection breaks, it may have been made or not, and it isn't tried again."""
import struct
import time

from sshlib import Channel, Reader, SSHError, number, string

INIT, VERSION, OPEN, CLOSE, READ, LSTAT, OPENDIR, READDIR, REALPATH = 1, 2, 3, 4, 5, 7, 11, 12, 16
WRITE, FSTAT, SETSTAT, REMOVE, MKDIR, RMDIR, RENAME, EXTENDED = 6, 8, 9, 13, 14, 15, 18, 200
TO_WRITE, AT_END, NEW, EMPTIED, ONLY_NEW = 2, 4, 8, 16, 32           # how a file is opened
REPLACES = b"posix-rename@openssh.com"         # what a server calls it, if it can replace a file by another in one step
STATUS, HANDLE, DATA, NAME, ATTRS = 101, 102, 103, 104, 105
OK, END, NO_FILE, DENIED, UNKNOWN = 0, 1, 2, 3, 8
FILE, FOLDER, LINK, OTHER = "file", "folder", "link", "other"
PIECE = 32768
AHEAD = 8                                       # pieces that are asked for before they are needed
KEPT = 24                                       # pieces that are kept, of all files
LONGEST = 20000                                 # milliseconds for all that one question takes; the kernel waits 30 s
LASTS = 3000                                    # milliseconds that what is known about a file is believed
MOST_FILES = 50000
MOST_LIST = 4 << 20                             # bytes, as the kernel takes them
MAX_ANSWER = 1 << 20


class Refused(Exception):
    """The server doesn't let us; number is that of errno."""

    def __init__(self, number):
        super().__init__(number)
        self.number = number


def old(when, most=LASTS):
    return time.ticks_diff(time.ticks_ms(), when) > most


def attributes(r):
    """(what it is, size, time)"""
    flags = r.number()
    size = r.number() << 32 | r.number() if flags & 1 else 0
    if flags & 2:
        r.bytes(8)
    mode = r.number() if flags & 4 else 0
    when = 0
    if flags & 8:
        r.number()
        when = r.number()
    if flags & 0x80000000:
        for _ in range(min(r.number(), 1000)):
            r.string()
            r.string()
    return {0o100000: FILE, 0o040000: FOLDER, 0o120000: LINK}.get(mode & 0o170000, OTHER), size, when


class Open:
    def __init__(self, handle, about):
        self.handle, self.about, self.used = handle, about, time.ticks_ms()
        self.pieces, self.asked, self.last = {}, {}, -1     # number of the piece: bytes


class SFTP:
    def __init__(self, t, folder, changes=False):
        self.t, self.data, self.need = t, bytearray(), None
        self.changes = changes
        self.answers, self.reads, self.last_id = {}, {}, 0
        self.known, self.files, self.left_out = {}, {}, {}
        self.begin()
        self.channel = Channel(t, self._came)
        if not self.channel.request("subsystem", string("sftp")):
            raise SSHError("The server lets nobody read files this way (it has no SFTP)")
        self.channel.write(number(5) + bytes([INIT]) + number(3))
        self.answers[0] = None                  # the first answer has no number
        p = self._wait(0)
        r = Reader(p, 5)
        self.replaces = False
        while r.at < len(p):                    # what it can do beyond the usual
            self.replaces |= r.string() == REPLACES
            r.string()
        try:
            self.top = self._real(folder or ".")
            about = self._about(self.top)
        except Refused:
            about = None
        if not about or about[0] != FOLDER:
            raise SSHError(f"There is no folder {folder or '.'} on the server, or you may not read it")

    # ---- packets ----
    def _came(self, data, error):
        if error:
            return
        self.data += data
        while len(self.data) >= 4:
            size = int.from_bytes(self.data[:4], "big")
            if not 0 < size <= MAX_ANSWER:
                raise SSHError("The server sent something that isn't right (an answer's size)")
            if len(self.data) < 4 + size:
                break
            p = bytes(self.data[4:4 + size])
            self.data = self.data[4 + size:]
            if p[0] == VERSION:
                n = 0
            else:
                n = Reader(p, 1).number()
            if n in self.reads:
                self._read_came(n, p)
            elif n in self.answers and self.answers[n] is None:
                self.answers[n] = p
            else:
                raise SSHError("The server answered what nobody asked")

    def _send(self, kind, rest):
        self.last_id = self.last_id % 0x7fffffff + 1
        self.channel.write(number(5 + len(rest)) + bytes([kind]) + number(self.last_id) + rest)
        return self.last_id

    def begin(self):
        """A new question: its time starts now."""
        self.since = time.ticks_ms()

    def _step(self):
        """Waits for something from the server; t.wait() gives up after a while."""
        if self.channel.done:
            raise SSHError("The connection has ended")
        if old(self.since, LONGEST):            # also if something comes all the time
            raise SSHError("The server takes too long")
        if not self.channel.poll():
            self.t.wait(self.t.sock, False)

    def _wait(self, n):
        while self.answers[n] is None:
            self._step()
        return self.answers.pop(n)

    def _call(self, kind, rest, want):
        n = self._send(kind, rest)
        self.answers[n] = None
        p = self._wait(n)
        r = Reader(p, 5)
        if p[0] == STATUS:
            code = r.number()
            if code in (NO_FILE, END):
                return None
            raise Refused(13 if code == DENIED else 5)
        if p[0] != want:
            raise SSHError("The server sent something unexpected")
        return r

    # ---- names ----
    def _real(self, path):
        r = self._call(REALPATH, string(path), NAME)
        if r is None or r.number() < 1:
            raise Refused(2)
        path = r.string().decode()
        if not path.startswith("/"):
            raise SSHError("The server sent something that isn't right (a path)")
        return path

    def _about(self, path):
        known = self.known.get(path)
        if known and not old(known[0]):
            return known[1]
        r = self._call(LSTAT, string(path), ATTRS)
        about = attributes(r) if r else None
        if len(self.known) > 2000:
            self.known.clear()
        self.known[path] = time.ticks_ms(), about
        return about

    def inside(self, path):
        return path == self.top or path.startswith(self.top.rstrip("/") + "/")

    def find(self, name):
        """(its path on the server, what it is, size, time), or None. name: "" or "/a/b", in the chosen folder."""
        path, about = self.top, self._about(self.top)
        for part in name.split("/")[1:]:
            if not about or about[0] != FOLDER or part in ("", ".", ".."):
                return None
            path = path.rstrip("/") + "/" + part
            about = self._about(path)
            if about and about[0] == LINK:
                try:
                    path = self._real(path)
                except (Refused, UnicodeError):
                    return None                 # it leads nowhere
                if not self.inside(path):
                    return None
                about = self._about(path)
        if not about or about[0] not in (FILE, FOLDER):
            return None
        return (path,) + about

    # ---- folders ----
    def listing(self, name):
        """[(name, what it is, size, time)], or None. Leaves out what Plan Π can't show: links to elsewhere, devices, odd names."""
        found = self.find(name)
        if not found or found[1] != FOLDER:
            return None
        path = found[0]
        r = self._call(OPENDIR, string(path), HANDLE)
        if r is None:
            return None
        handle, out, seen, size = string(r.string()), [], set(), 0
        odd = 0
        while True:
            r = self._call(READDIR, handle, NAME)
            if r is None:
                break
            count = r.number()
            if not count:
                break
            for _ in range(count):
                raw = r.string()
                r.string()
                about = attributes(r)
                if raw in (b".", b".."):
                    continue
                if not 0 < len(raw) < 256 or b"/" in raw or min(raw) < 32 or 127 in raw or raw in seen:
                    odd += 1
                    continue
                size += len(raw) + 9
                if len(out) >= MOST_FILES or size > MOST_LIST:
                    self._call(CLOSE, handle, STATUS)
                    raise Refused(27)
                try:
                    n = raw.decode()
                except UnicodeError:
                    odd += 1
                    continue
                seen.add(raw)
                out.append((n,) + about)
        self._send_close(handle)
        now, files = time.ticks_ms(), []
        if len(self.known) + len(out) > 2000:
            self.known.clear()
        for n, kind, size, when in out:
            if len(out) <= 1000:
                self.known[path.rstrip("/") + "/" + n] = now, (kind, size, when)
            if kind == LINK:
                real = self.find(name + "/" + n)
                if not real:
                    odd += 1
                    continue
                kind, size, when = real[1:]
            if kind in (FILE, FOLDER):
                files.append((n, kind, size, when))
            else:
                odd += 1
        if len(self.left_out) > 100:
            self.left_out.clear()
        self.left_out[name] = odd
        return files

    def about(self, name):
        """1 for a link, plus twice the number of names that were left out of the last list of this folder."""
        found = self.find(name)
        if not found:
            raise Refused(2)
        folder, _, last = name.rpartition("/")
        about = last and self._about(self.find(folder)[0].rstrip("/") + "/" + last)
        return int(bool(about) and about[0] == LINK) + 2 * self.left_out.get(name, 0)

    def home(self):
        """The folder where the user of the server is after logging in."""
        self.begin()
        return self._real(".")

    def _send_close(self, handle):
        n = self._send(CLOSE, handle)
        self.reads[n] = None, 0, b""            # nobody waits for the answer

    # ---- files ----
    def read(self, name, offset, size):
        """Some of these bytes, at least one; b"" at the end; None if there is no such file."""
        file = self.files.get(name)
        if file and (old(file.used, 60000) or offset == 0 and old(file.used)):
            self.forget(name)                   # another program may read it anew, and it can have changed
            file = None
        if not file:
            found = self.find(name)
            if not found:
                return None
            if found[1] != FILE:
                raise Refused(21)
            if found[2] >= 1 << 31:
                raise Refused(27)               # too large for Plan Π
            r = self._call(OPEN, string(found[0]) + number(1) + number(0), HANDLE)
            if r is None:
                return None
            while len(self.files) >= 4:
                self.forget(min(self.files, key=lambda n: self.files[n].used))
            file = self.files[name] = Open(string(r.string()), found)
        file.used = time.ticks_ms()
        first = offset // PIECE
        self._want(file, first)
        if first == file.last + 1 or first == file.last:
            for n in range(first + 1, first + 1 + AHEAD):
                if n * PIECE < file.about[2]:
                    self._want(file, n)
        file.last = first
        while first not in file.pieces:
            if file.asked.get(first):
                raise Refused(file.asked.pop(first))
            self._step()
        out, at = bytearray(), offset
        while at < offset + size:
            piece = file.pieces.get(at // PIECE)
            part = piece[at % PIECE:at % PIECE + offset + size - at] if piece else b""
            if not part:
                break
            out += part
            at += len(part)
            if len(piece) < PIECE:
                break
        for n in sorted(file.pieces):           # what lies behind isn't needed again soon
            if len(file.pieces) <= KEPT // max(len(self.files), 1):
                break
            if n < first:
                del file.pieces[n]
        while len(file.pieces) > KEPT:
            del file.pieces[max(file.pieces)]
        return bytes(out)

    def _want(self, file, n):
        if n not in file.pieces and n not in file.asked:
            file.asked[n] = 0                   # or the error, when it has come
            self._ask_piece(file, n, b"")

    def _ask_piece(self, file, n, have):
        at = n * PIECE + len(have)
        self.reads[self._send(READ, file.handle + number(at >> 32) + number(at & 0xffffffff) + number(PIECE - len(have)))] = file, n, have

    def _read_came(self, number_, p):
        file, n, have = self.reads.pop(number_)
        if file is None:
            return
        r = Reader(p, 5)
        if p[0] == DATA:
            data = r.string()
            if not data or len(have) + len(data) > PIECE:
                raise SSHError("The server sent something that isn't right (a piece of a file)")
            have += data
            size = file.about[2]
            if len(have) < PIECE and not (size and n * PIECE + len(have) >= size):     # it may give less than asked for; the end is told by a status
                self._ask_piece(file, n, have)
                return
        elif p[0] == STATUS:
            code = r.number()
            if code != END:
                file.asked[n] = 13 if code == DENIED else 5
                return
        else:
            raise SSHError("The server sent something unexpected")
        file.asked.pop(n, None)
        file.pieces[n] = have

    def forget(self, name):
        file = self.files.pop(name)
        self._send_close(file.handle)

    # ---- changes ----
    def _sent(self, kind, rest):
        n = self._send(kind, rest)
        self.answers[n] = None
        return n

    def _settle(self, n, otherwise=121):
        """Waits until this is done. otherwise: the number of errno if the server only says that it didn't work."""
        p = self._wait(n)
        if p[0] != STATUS:
            raise SSHError("The server sent something unexpected")
        code = Reader(p, 5).number()
        if code != OK:
            raise Refused({NO_FILE: 2, DENIED: 13, UNKNOWN: 95}.get(code, otherwise))

    def _written(self, path):
        """What was known about this file isn't true any more."""
        self.known.pop(path, None)
        for n in [n for n, file in self.files.items() if file.about[0] == path]:
            self.forget(n)

    def _changed(self, path):
        """The same, also for what is in it and what it is in."""
        below = path.rstrip("/") + "/"
        for p in [p for p in self.known if p == path or p.startswith(below)]:
            del self.known[p]
        self.known.pop(path.rpartition("/")[0] or "/", None)
        for n in [n for n, file in self.files.items() if file.about[0] == path or file.about[0].startswith(below)]:
            self.forget(n)

    def _place(self, name, links=True):
        """The path on the server for something in a folder that exists, whether it is there itself or not. A link isn't followed.
        links: whether the way to it may lead through links."""
        if not self.changes:
            raise Refused(13)
        folder, _, last = name.rpartition("/")
        if last in ("", ".", ".."):
            raise Refused(22)
        found = self.find(folder)
        if not found or found[1] != FOLDER:
            raise Refused(20 if found else 2)
        if not links and found[0] != ((self.top.rstrip("/") + folder) or "/"):
            raise Refused(13)
        path = found[0].rstrip("/") + "/" + last
        self.known.pop(path, None)              # now it matters
        return path

    def _there(self, name):
        """(path, what it is) of something that can be seen here. For a link: LINK."""
        path = self._place(name)
        about = self._about(path)
        if not about or not self.find(name):
            raise Refused(2)
        return path, about[0]

    def _open(self, path, how):
        n = self._sent(OPEN, string(path) + number(how) + number(0))
        p = self._wait(n)
        if p[0] == HANDLE:
            return string(Reader(p, 5).string())
        self.answers[n] = p
        self._settle(n)
        raise SSHError("The server sent something unexpected")

    def write(self, name, offset, data, how=0):
        """Into a file that exists. how: AT_END, or EMPTIED before."""
        self._place(name)
        found = self.find(name)
        if not found:
            raise Refused(2)
        path, kind, size, _ = found
        if kind != FILE:
            raise Refused(21)
        handle = self._open(path, TO_WRITE | how)       # never makes one
        at = size if how == AT_END else 0 if how == EMPTIED else offset
        self._written(path)
        sent = []
        for i in range(0, len(data), PIECE):
            sent.append(self._sent(WRITE, handle + number(at + i >> 32) + number(at + i & 0xffffffff) + string(data[i:i + PIECE])))
        about, closed = self._sent(FSTAT, handle), self._sent(CLOSE, handle)
        wrong = None
        for n in sent + [closed]:               # all answers must be fetched, whatever they say
            try:
                self._settle(n)
            except Refused as e:
                wrong = wrong or e
        p = self._wait(about)
        if wrong:
            raise wrong
        if p[0] == ATTRS:
            about = attributes(Reader(p, 5))
            if about[0] == FILE:
                self.known[path] = time.ticks_ms(), about

    def create(self, name):
        """A new, empty file. Never where something is, also if it is a link to a file that isn't there."""
        path = self._place(name)
        if self._about(path):
            raise Refused(17 if self.find(name) else 13)
        self.known.pop(path, None)
        handle = self._open(path, TO_WRITE | NEW | ONLY_NEW)
        self._changed(path)
        self._settle(self._sent(CLOSE, handle))

    def resize(self, name, size):
        self._place(name)
        found = self.find(name)
        if not found or found[1] != FILE:
            raise Refused(21 if found else 2)
        self._written(found[0])
        self._settle(self._sent(SETSTAT, string(found[0]) + number(1) + number(0) + number(size)))

    def mkdir(self, name):
        path = self._place(name)
        if self._about(path):
            raise Refused(17 if self.find(name) else 13)
        self._changed(path)
        self._settle(self._sent(MKDIR, string(path) + number(0)))

    def remove(self, name):
        """A file, an empty folder, or a link, but not what that leads to. Nor anything on a way through a link:
        whoever removes a folder with all that is in it doesn't mean what is elsewhere."""
        self._place(name, False)
        path, kind = self._there(name)
        self._changed(path)
        self._settle(self._sent(RMDIR if kind == FOLDER else REMOVE, string(path)), 39 if kind == FOLDER else 121)

    def rename(self, name, to):
        """Replaces a file, but only by a file, and in one step."""
        path, kind = self._there(name)
        new = self._place(to)
        if new == path:
            return
        if new.startswith(path + "/"):
            raise Refused(22)
        there, replace = self._about(new), False
        if there:
            old = self.find(to)
            if not old or old[1] != FILE or self.find(name)[1] != FILE:
                raise Refused(17 if old else 13)
            if not self.replaces:
                raise Refused(17)
            replace = True
        self._changed(path)
        self._changed(new)
        self._settle(self._sent(EXTENDED, string(REPLACES) + string(path) + string(new)) if replace else self._sent(RENAME, string(path) + string(new)))

    def alive(self):
        """Raises SSHError if the server doesn't answer."""
        self.begin()
        self._call(LSTAT, string(self.top), ATTRS)


def pack_list(files):
    """For planpi: see Served.reply()"""
    return b"".join([struct.pack("<iI", -2 if kind == FOLDER else min(size, 0x7fffffff), when & 0xffffffff) + name.encode() + b"\0" for name, kind, size, when in files])
