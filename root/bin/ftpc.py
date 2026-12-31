"""ftpc: talks to an FTP server for /apps/FTP.py, which starts it: ftpc.py FOLDER PID.

It gets a line to read: the account, as JSON. In its folder, /tmp/ftp/NUMBER, are

    do          orders, a line of JSON for each: [number, what, more...]: list, what, get, put, mkdir, rmdir, delete, rename
    said        the answers: [number, "ok", result] or [number, "wrong", text]; with number 0 what happens to the connection
    at          the number of an order, and how many bytes of its file have gone, or have come
    down        the file that is coming: whoever wanted it takes it away
    want        the same, and from where on the next bytes of the file that is going should be; they come as up-NUMBER-WHERE
    stop        the number of an order that isn't wanted any more

A server is not to be trusted. So this is a limited program, which can reach nothing but that folder and the network: the window
looks through all that it says, and it alone touches the user's files. The password is only in memory."""
import json
import os
import re
import select
import sys
import time
from calendar import timegm
from errno import EAGAIN

import _tls
import planpi
import socket

CERTIFICATES = "/lib/certificates.pem"
PATIENCE, QUIET = 30, 60                        # seconds for an answer; and in which nothing of a file moves
MOST_NAMES, MOST_LIST, PIECE = 20000, 4 << 20, 32768
TRIES = 4                                       # connections for one file, if they break and nothing comes any more
MONTHS = "jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"
FOLDER, GUARD = "", 0


class Wrong(Exception):
    """The server says no, or it can't be done. code: that of its answer."""

    def __init__(self, text, code=0):
        super().__init__(text)
        self.code = code


class Stopped(Exception):
    pass


class Lost(Exception):
    """There is no connection any more."""


class End(Exception):
    """It makes no sense to go on; the window was told why."""


def clean(text, most=300):
    return "".join([c if c >= " " and c != "\x7f" else " " for c in text]).strip()[:most]


def tell(*what):
    planpi.append(FOLDER + "/said", json.dumps(what) + "\n")


def wanted():
    return planpi.running(GUARD) and os.path.isdir(FOLDER)


def reason(e):
    return {110: "it doesn't answer", 111: "it takes no connection there", 104: "the connection broke", 28: "there is no room"}.get(getattr(e, "errno", None)) or clean(str(e)) or "it broke"


class Server:
    def __init__(self, account):
        self.host, self.port, self.kind = account["host"], int(account["port"]), account["kind"]
        self.user, self.password = account["user"], account["password"]
        self.pin = bytes.fromhex(account["pin"]) if account.get("pin") else None
        for text in self.host, self.user, self.password:
            if any(c < " " or c == "\x7f" for c in text):
                raise ValueError("that can't be in a name or password")
        self.s = self.raw = self.data = None
        self.coding, self.extended = "utf-8", True
        self.trusted = None
        self.home, self.used = "/", 0
        if self.kind != "plain":
            with open(CERTIFICATES, "rb") as f:
                self.trusted = _tls.Certificates(f.read(), self.pin)

    # ---- the connection for commands ----
    def secure(self, raw):
        """Files show the same certificate, or prove that they belong to the connection for commands."""
        raw.settimeout(PATIENCE)
        return _tls.wrap(raw, self.host, self.trusted, None)

    def connect(self):
        self.drop()
        self.raw = self.s = socket.create_connection((self.host, self.port), PATIENCE)
        self.ip = self.raw.getpeername()[0]
        self.rest = b""
        try:
            if self.kind == "implicit":
                self.s = self.secure(self.raw)
            self.reply(2)
            if self.kind == "tls":
                try:
                    self.ask("AUTH TLS")
                except Wrong:
                    tell(0, "plain")            # never the password without the user's word
                    raise End from None
                if self.rest:
                    raise Wrong("It says something before the encryption begins: maybe somebody is in between")
                self.s = self.secure(self.raw)
        except _tls.SSLCertVerificationError as e:
            seen = self.trusted.seen()
            tell(0, "certificate", seen.hex() if seen else "", clean(e.args[1] if len(e.args) > 1 else str(e)))
            raise End from None
        code, text = self.ask("USER " + self.user, "23")
        if code == 331:
            code, text = self.ask("PASS " + self.password, "23")
        if code >= 300:
            raise Wrong("It wants something more than a name and a password")
        self.can = self.features()
        if self.kind != "plain":
            try:
                self.ask("PBSZ 0")
                self.ask("PROT P")
            except Wrong as e:
                raise Wrong(f"It would send the files without encryption, so nothing is sent ({e})") from None
        if "UTF8" in self.can:
            try:
                self.ask("OPTS UTF8 ON")
            except Wrong:
                pass
        self.ask("TYPE I")
        try:
            m = re.search(r'"((?:[^"]|"")*)"', self.ask("PWD")[1])
            self.home = m[1].replace('""', '"') if m and m[1][:1] == "/" else "/"
        except Wrong:
            pass

    def drop(self):
        """Without telling the server that a file was complete."""
        self.drop_data()
        for s in self.raw, self.s:
            if s:
                try:
                    s.close()
                except OSError:
                    pass
        self.s = self.raw = None

    def features(self):
        try:
            lines = self.ask("FEAT")[1].upper().split("\n")
        except Wrong:
            return set()
        return {line.strip().split(" ")[0] if not line.strip().startswith("REST") else line.strip() for line in lines}

    def line(self):
        while b"\n" not in self.rest:
            if len(self.rest) > 8192:
                raise Wrong("It says something that isn't FTP")
            more = self.s.recv(2048)
            if not more:
                raise OSError(104)
            self.rest += more
        line, _, self.rest = self.rest.partition(b"\n")
        try:
            return line.decode(self.coding).rstrip("\r")
        except UnicodeError:
            return line.decode("latin-1").rstrip("\r")

    def reply(self, kinds="2"):
        """(code, text). kinds: what the code may begin with."""
        line = self.line()
        if not re.match(r"\d\d\d[ -]", line + " "):
            raise Wrong("It says something that isn't FTP")
        code, lines = line[:3], [line[4:]]
        if line[3:4] == "-":
            while True:
                line = self.line()
                if line[:3] == code and line[3:4] in (" ", ""):
                    break
                lines.append(line[4:] if line[:4] == code + "-" else line)
                if len(lines) > 500:
                    raise Wrong("It says too much")
        self.used = time.ticks_ms()
        if code == "421":
            raise OSError(104)                  # it closes the connection
        if code[0] not in str(kinds):
            raise Wrong(clean(" ".join(lines[-3:])) or "no", int(code))
        return int(code), "\n".join(lines)

    def put_line(self, line):
        if any(c in line for c in "\r\n\0"):
            raise Wrong("That can't be in a name")
        self.s.sendall(line.encode(self.coding) + b"\r\n")

    def ask(self, line, kinds="2"):
        self.put_line(line)
        return self.reply(kinds)

    def alive(self):
        """Before something that must not be done twice."""
        if self.s and time.ticks_diff(time.ticks_ms(), self.used) < 20000:
            return
        try:
            if self.s:
                self.ask("NOOP", "25")
                return
        except (OSError, Wrong):
            pass
        self.connect()

    # ---- the connection for files ----
    def drop_data(self):
        for s in self.data or ():
            try:
                s.close()
            except OSError:
                pass
        self.data = None

    def port_for_data(self):
        if self.extended:
            try:
                m = re.search(r"\(\|\|\|(\d+)\|\)", self.ask("EPSV")[1])
                if m:
                    return int(m[1])
            except Wrong:
                pass
            self.extended = False
        m = re.search(r"\d+,\d+,\d+,\d+,(\d+),(\d+)", self.ask("PASV")[1])
        if not m:
            raise Wrong("It doesn't say where files are to be had")
        return int(m[1]) * 256 + int(m[2])      # the address that it says is left out: files only come from the server itself

    def open_data(self, line, start=0):
        """The connection for what line gets or sends; it doesn't wait any more."""
        port = self.port_for_data()
        if not 0 < port < 65536:
            raise Wrong("It doesn't say where files are to be had")
        raw = socket.create_connection((self.ip, port), PATIENCE)
        self.data = raw,
        if start:
            self.ask(f"REST {start}", "3")
        self.ask(line, "1")
        s = raw
        if self.kind != "plain":
            try:
                s = self.secure(raw)
            except _tls.SSLCertVerificationError:
                raise Wrong("The connection for the file has another certificate, so it isn't used") from None
            self.data = raw, s
        raw.settimeout(0)
        return s

    def ready(self, s, sends, number, since):
        poll = select.poll()
        poll.register(s, select.POLLOUT if sends else select.POLLIN)
        if not poll.poll(500) and time.ticks_diff(time.ticks_ms(), since) > QUIET * 1000:
            raise OSError(110)
        self.look(number)

    def look(self, number):
        if not wanted():
            raise End
        try:
            with open(FOLDER + "/stop") as f:
                if f.read().strip() == str(number):
                    raise Stopped
        except OSError:
            pass

    def receive(self, s, number, take):
        """Gives take() all that comes. Returns whether its end was told; only encryption can."""
        since = time.ticks_ms()
        while True:
            try:
                data = s.recv(PIECE)
            except OSError as e:
                if e.errno != EAGAIN:
                    if self.kind != "plain" and e.errno == 104:
                        return False            # it may be complete all the same: some servers forget to say so
                    raise
                data = None
            if data is None:
                self.ready(s, False, number, since)
            elif not data:
                return True
            else:
                take(data)
                since = time.ticks_ms()
                self.look(number)

    def send(self, s, data, number):
        view, since = memoryview(data), time.ticks_ms()
        while len(view):
            try:
                n = s.send(view)
            except OSError as e:
                if e.errno != EAGAIN:
                    raise
                n = None
            if n:
                view, since = view[n:], time.ticks_ms()
            else:
                self.ready(s, True, number, since)

    # ---- orders ----
    def size(self, path):
        try:
            text = self.ask("SIZE " + path)[1].strip()
            return int(text) if text.isdigit() else None
        except Wrong:
            return None

    def list(self, number, path):
        self.ask("CWD " + path)
        got, size = [], 0
        machine = any(f.startswith("MLS") for f in self.can)

        def take(data):
            nonlocal size
            size += len(data)
            if size > MOST_LIST:
                raise Wrong("There is too much in this folder")
            got.append(bytes(data))
        try:
            s = self.open_data("MLSD" if machine else "LIST -a")
        except Wrong as e:
            if not machine or e.code not in (500, 501, 502, 504):
                raise
            self.drop_data()
            self.can = {f for f in self.can if not f.startswith("MLS")}
            return self.list(number, path)
        self.receive(s, number, take)
        self.drop_data()
        self.reply()
        got = b"".join(got)
        try:
            text = got.decode("utf-8")
        except UnicodeError:
            text = got.decode("latin-1")
            self.coding = "latin-1"             # names are sent back in the same way
        out = []
        for line in text.split("\n"):
            entry = (by_machine if machine else by_eye)(line.rstrip("\r"))
            if entry and entry[0] not in (".", ".."):
                out.append(entry)
                if len(out) > MOST_NAMES:
                    raise Wrong("There is too much in this folder")
        return out

    def what(self, path):
        """What a link leads to."""
        try:
            self.ask("CWD " + path)
            return "folder"
        except Wrong:
            return "file"

    def again(self, tries):
        """After the connection broke."""
        for wait in range(tries, TRIES):
            tell(0, "text", "The connection broke. Trying again...")
            try:
                return self.connect()
            except OSError:
                for _ in range(wait * 2 + 1):
                    if not wanted():
                        raise End from None
                    time.sleep(1)
        raise Lost

    def get(self, number, path, size, go_on):
        """Into the file "down". When the connection breaks, it goes on where that happened."""
        file, tries = FOLDER + "/down", 0
        if not go_on and os.path.exists(file):
            os.remove(file)
        while True:
            have = os.stat(file).st_size if os.path.exists(file) else 0
            try:
                whole = self.size(path)
                if have and ("REST STREAM" not in self.can or whole is None or whole < have or size is not None and whole != size):
                    have = 0                    # it can't, or the file is another one now
                size = whole
                with open(file, "r+b" if have else "wb") as f:
                    f.seek(have)
                    told, at = 0, have

                    def take(data):
                        nonlocal told, at
                        f.write(data)
                        at += len(data)
                        if time.ticks_diff(time.ticks_ms(), told) > 300:
                            told = time.ticks_ms()
                            planpi.replace(FOLDER + "/at", None, f"{number} {at}")
                    ended = self.receive(self.open_data("RETR " + path, have), number, take)
                self.drop_data()
                self.reply()
                if size is not None and at != size or size is None and not ended:
                    raise OSError(104)
                return at
            except OSError as e:
                if e.errno == 28:
                    self.drop()
                    raise
                if os.path.exists(file) and os.stat(file).st_size > have:
                    tries = 0
                tries += 1
                self.again(tries)

    def piece(self, number, at):
        """The bytes from there on, which the window brings."""
        file, since = f"{FOLDER}/up-{number}-{at}", time.ticks_ms()
        planpi.replace(FOLDER + "/want", None, f"{number} {at}")
        while True:
            seen = planpi.changes(FOLDER)
            if os.path.exists(file):
                with open(file, "rb") as f:
                    data = f.read()
                os.remove(file)
                return data
            self.look(number)
            if time.ticks_diff(time.ticks_ms(), since) > 600000:
                raise Stopped
            planpi.wait_change(FOLDER, seen, 1)
            if time.ticks_diff(time.ticks_ms(), self.used) > 30000 and self.data is None:
                self.alive()

    def put(self, number, path, size):
        at, tries, best, sent = 0, 0, 0, 0      # sent: some of the last piece may have arrived
        while True:
            try:
                s = self.open_data("STOR " + path, at)
                while at < size:
                    data = self.piece(number, at)
                    if not data or at + len(data) > size:
                        raise Wrong("The file has changed meanwhile")
                    sent = at + len(data)
                    self.send(s, data, number)
                    at += len(data)
                    planpi.replace(FOLDER + "/at", None, f"{number} {at}")
                if s is not self.raw and self.kind != "plain":
                    raw = self.data[0]
                    raw.settimeout(PATIENCE)
                    s.end()
                    try:                        # what comes yet has to be read, or closing it could throw away what is on its way
                        while s.recv(1000):
                            pass
                    except OSError:
                        pass
                self.drop_data()
                self.reply()
                there = self.size(path)
                if there is not None and there != size:
                    raise Wrong(f"Only {there} of {size} bytes are there")
                return at
            except OSError:
                tries = 1 if at > best else tries + 1
                best = max(best, at)
                self.again(tries)
                there = self.size(path) if "REST STREAM" in self.can else None
                at = there if there and there <= sent else 0    # what is lost must be sent again

    def do(self, number, what, *args):
        if what == "get":
            return self.get(number, *args)
        if what == "put":
            return self.put(number, *args)
        if what == "list":
            return self.list(number, *args)
        if what == "what":
            return self.what(*args)
        if what in ("mkdir", "rmdir", "delete"):
            self.ask({"mkdir": "MKD ", "rmdir": "RMD ", "delete": "DELE "}[what] + args[0])
        elif what == "rename":
            self.ask("RNFR " + args[0], "3")
            self.ask("RNTO " + args[1])
        else:
            raise Wrong("What?")

    def order(self, number, what, *args):
        try:
            try:
                self.look(number)               # it may have been stopped before it began
                self.alive()
                try:
                    result = self.do(number, what, *args)
                except OSError as e:
                    if e.errno == 28 or what in ("get", "put"):
                        raise
                    self.drop()
                    if what not in ("list", "what"):
                        raise Lost from None    # maybe it was done, maybe not
                    self.connect()
                    result = self.do(number, what, *args)
                tell(number, "ok", result)
            except Wrong as e:
                if self.data:                   # nobody knows what the server says next
                    self.drop()
                tell(number, "wrong", f"{e}")
            except Stopped:
                if self.s:
                    try:                        # or it would take the beginning of a file for all of it
                        self.put_line("ABOR")
                        self.raw.settimeout(3)
                        self.reply("123456789")
                    except (OSError, Wrong):
                        pass
                self.drop()
                tell(number, "stopped")
        except Lost:
            self.drop()
            tell(number, "lost", "The connection broke")
        except (OSError, ValueError, MemoryError) as e:
            self.drop()
            tell(number, "wrong" if getattr(e, "errno", 0) == 28 else "lost", reason(e))

    def run(self):
        asked = time.ticks_ms()
        while wanted():
            seen = planpi.changes(FOLDER)
            orders = (planpi.take(FOLDER + "/do") or "").split("\n") if planpi.changes(FOLDER + "/do") else []
            for line in orders:
                if line:
                    self.order(*json.loads(line))
                    asked = time.ticks_ms()
            if self.s and not orders and time.ticks_diff(time.ticks_ms(), self.used) > 45000 and time.ticks_diff(time.ticks_ms(), asked) < 1800000:
                try:                            # so that nobody on the way forgets the connection; for half an hour
                    self.ask("NOOP", "25")
                except (OSError, Wrong):
                    self.drop()                 # the next order makes another one
            if not orders:
                planpi.wait_change(FOLDER, seen, 5)


def by_machine(line):
    """[name, what it is, size, time] from a line of MLSD."""
    facts, space, name = line.partition(" ")
    if not space or not usable(name):
        return None
    facts = {k.lower(): v for k, _, v in (f.partition("=") for f in facts.split(";")) if k}
    kind = facts.get("type", "").lower()
    if kind in ("cdir", "pdir"):
        return None
    size, when = facts.get("size", ""), facts.get("modify", "")
    try:
        when = timegm(tuple(int(when[a:b]) for a, b in ((0, 4), (4, 6), (6, 8), (8, 10), (10, 12), (12, 14)))) if when[:14].isdigit() and len(when) >= 14 else None
    except (ValueError, OverflowError):
        when = None
    return [name, "folder" if kind == "dir" else "link" if "link" in kind else "file", int(size) if size.isdigit() else 0, when]


UNIX = re.compile(r"([-dl])[-rwxsStTl]+[.+@]?\s+(?:\d+\s+)?\S+\s+(?:\S+\s+)?(\d+)\s+([A-Za-z]+)\s+(\d+)\s+(\d+:\d+|\d+) (.+)$")
DOS = re.compile(r"(\d+)-(\d+)-(\d+)\s+(\d+):(\d+)\s*([AP]M)?\s+(<DIR>|\d+)\s+(.+)$")


def by_eye(line):
    """The same from a line of LIST, which has no rules: as most servers write it."""
    m = UNIX.match(line)
    if m:
        kind, size, month, day, year, name = m.groups()
        if kind == "l":
            name = name.partition(" -> ")[0]
        when = None
        if month.lower()[:3] in MONTHS:
            month, now = MONTHS.index(month.lower()[:3]) + 1, time.localtime()
            hour, colon, minute = year.partition(":")
            if colon:                           # of the last twelve months
                year = now[0] - ((month, int(day)) > (now[1], now[2] + 1))
            try:
                when = int(time.mktime((int(year), month, int(day), int(hour) if colon else 0, int(minute) if colon else 0, 0, 0, 0, -1)))
            except (ValueError, OverflowError):
                pass
        return [name, {"d": "folder", "l": "link"}.get(kind, "file"), int(size), when] if usable(name) else None
    m = DOS.match(line)
    if m and usable(m[8]):
        month, day, year, hour, minute = (int(m[i]) for i in range(1, 6))
        if m[6]:
            hour = hour % 12 + 12 * (m[6] == "PM")
        try:
            when = int(time.mktime((year + 2000 if year < 100 else year, month, day, hour, minute, 0, 0, 0, -1)))
        except (ValueError, OverflowError):
            when = None
        return [m[8], "folder" if m[7] == "<DIR>" else "file", 0 if m[7] == "<DIR>" else int(m[7]), when]
    return None


def usable(name):
    return 0 < len(name) < 256 and "/" not in name and all(c >= " " and c != "\x7f" for c in name)


def main():
    global FOLDER, GUARD
    if len(sys.argv) != 3 or not re.match(r"/tmp/ftp/\d+$", sys.argv[1]) or not sys.argv[2].isdigit():
        sys.exit(print(__doc__))
    FOLDER, GUARD = sys.argv[1], int(sys.argv[2])
    try:
        os.listdir("/limits")
        sys.exit("ftpc: /limits/bin/ftpc.py is missing")        # never without them
    except PermissionError:
        pass
    server = None
    try:
        server = Server(json.loads(sys.stdin.readline()))
        server.connect()
        tell(0, "connected", server.home, server.s.version() if server.kind != "plain" else "")
        server.run()
    except End:
        pass
    except (Wrong, OSError, ValueError, KeyError) as e:
        tell(0, "refused", reason(e) if isinstance(e, OSError) else clean(str(e)))
    finally:
        if server:
            server.drop()


if __name__ == "__main__":
    main()
