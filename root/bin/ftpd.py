"""ftpd: the FTP server. "ftp on" starts it; "ftp" says more.

Only the addresses in /ftp/settings may connect: others are cut off before they are sent anything. Then a user of
/ftp/users and their password are needed. The server itself runs with the limits in /limits/bin/ftpd.py, in user mode:
it can't reach any files but those of its users. Only passive connections: this computer never connects to others."""
import os
import select
import sys
import time

import ftp_settings as ftp
import planpi
from errno import EAGAIN, ENOENT
from planpi import changes
from socket import socket

MAX_SESSIONS, MAX_LINE, PIECE = 8, 1000, 32768
MAX_FAILURES, SHUT_OUT = 5, 300                     # wrong passwords from an address, and then so many seconds without it
LOGIN_TIME, IDLE_TIME, DATA_TIME = 60, 600, 60      # seconds
LOG = ftp.STATE + "/log"
ENOSPC = 28
MONTHS = "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"
BEFORE_LOGIN = "USER", "PASS", "QUIT", "FEAT", "SYST", "NOOP", "OPTS", "HELP", "AUTH"


def now():
    return time.ticks_ms() // 1000


def log(ip, text):
    t = time.localtime()
    line = "%d-%02d-%02d %02d:%02d:%02d %s %s\n" % (tuple(t[:6]) + (ip, "".join(c if c >= " " else "?" for c in text)[:300]))
    try:
        if os.path.exists(LOG) and os.stat(LOG).st_size > 65536:
            with open(LOG) as f:
                old = f.read()
            planpi.replace(LOG, None, old[old.index("\n", len(old) // 2) + 1:])
        planpi.append(LOG, line)
    except (OSError, ValueError):
        pass


def would_wait(e):
    return e.errno == EAGAIN


class Session:
    def __init__(self, server, s, ip):
        self.server, self.s, self.ip = server, s, ip
        s.settimeout(0)
        self.got, self.out = b"", b""               # an unfinished line; answers still to be sent
        self.name = self.user = None                # user: from its file, after the password
        self.cwd, self.rest, self.old = "/", 0, None
        self.listener = self.data = self.job = None
        self.seen, self.begun, self.hold, self.ending = now(), now(), 0, False
        self.answer(220, "planpi")

    # ---- the connection for commands ----
    def answer(self, code, text, *lines):
        """With lines: an answer of several lines."""
        if lines:
            text = f"{code}-{text}\r\n" + "".join(f" {line}\r\n" for line in lines) + f"{code} End"
        else:
            text = f"{code} {text}"
        self.out += (text + "\r\n").encode()

    def send(self):
        while self.out:
            try:
                self.out = self.out[self.s.send(self.out):]
            except OSError as e:
                if would_wait(e):
                    return
                raise
        if self.ending:
            self.close()

    def receive(self):
        try:
            data = self.s.recv(4096)
        except OSError as e:
            if would_wait(e):
                return
            raise
        if not data:
            return self.close()
        self.seen = now()
        self.got += data

    def commands(self):
        """Those that have arrived; one at a time, and none while files are on their way, but ABOR and QUIT."""
        while self.s and not self.ending and time.ticks_diff(time.ticks_ms(), self.hold) >= 0:
            line, end, rest = self.got.partition(b"\n")
            if not end:
                if len(self.got) > MAX_LINE:
                    self.answer(500, "This line is too long")
                    self.ending = True
                return
            while line[:1] and line[0] in (0xFF, 0xF4, 0xF2):   # telnet signs, which some send before ABOR
                line = line[1:]
            word, _, argument = line.rstrip(b"\r").partition(b" ")
            word = word.decode("ascii", "replace").upper()
            if self.job and word != "ABOR":
                return
            self.got = rest
            self.command(word, argument)

    def command(self, word, argument):
        try:
            argument = argument.decode()
        except UnicodeError:
            return self.answer(501, "Names must be UTF-8")
        if len(argument) > MAX_LINE or any(c < " " or c == "\x7f" for c in argument):
            return self.answer(501, "This can't be in a name")
        what = getattr(self, "do_" + word, None) if word.isalpha() and len(word) < 5 else None
        if not what:
            return self.answer(502, "This command is not known here")
        if not self.user and word not in BEFORE_LOGIN:
            return self.answer(530, "Name and password first")
        if word not in ("RNTO", "RNFR"):
            self.old = None
        try:
            what(argument)
        except OSError as e:
            self.failed(e)
        if word not in ("REST", "PASV", "EPSV", "TYPE"):
            self.rest = 0

    def failed(self, e):
        if e.errno == ENOSPC:
            self.answer(452, "There is no room for it")
        else:
            self.answer(550, "There is no such file or folder" if e.errno == ENOENT else "Not possible" if not isinstance(e, PermissionError) else "Not allowed")

    def close(self):
        self.drop_data()
        if self.s:
            self.s.close()
            self.s = None
            if self.user:
                log(self.ip, f"{self.name} left")

    # ---- paths ----
    def path(self, argument):
        """(as the user sees it, the real one). Whatever is asked for, it is inside the user's folder."""
        shown = os.path.normpath("/" + (argument if argument.startswith("/") else self.cwd + "/" + argument))
        shown = "/" + shown.lstrip("/")
        parts = [p for p in shown.split("/") if p]
        if ".." in parts:                           # normpath leaves none; if it ever did, this would matter
            raise PermissionError(1, "outside")
        home = self.user["folder"].rstrip("/")
        return shown, (home + "/" + "/".join(parts)).rstrip("/") or "/"

    def may_write(self):
        if self.user.get("write") != "yes":
            self.answer(550, "This user can only read")
            return False
        return True

    # ---- who it is ----
    def do_USER(self, name):
        if self.user:
            return self.answer(530, "Already somebody")
        self.name = name[:40]
        self.answer(331, "And the password")

    def do_PASS(self, password):
        if self.user or not self.name:
            return self.answer(503, "The name first")
        user = ftp.load(f"{ftp.USERS}/{self.name}") if ftp.good_name(self.name) else {}
        if ftp.right_password(user, password) and user.get("folder", "").startswith("/"):
            self.user = user
            self.server.failures.pop(self.ip, None)
            log(self.ip, f"{self.name} came")
            return self.answer(230, "Welcome")
        count = self.server.failures.get(self.ip, (0, 0))[0] + 1
        if len(self.server.failures) > 200:
            self.server.failures.clear()
        self.server.failures[self.ip] = count, now()
        log(self.ip, f"wrong name or password ({self.name})")
        self.hold = time.ticks_add(time.ticks_ms(), 1500)       # not many attempts in a second
        self.answer(530, "Wrong name or password")
        self.name = None
        self.ending = count >= MAX_FAILURES

    def do_AUTH(self, _):
        self.answer(502, "There is no encryption here")

    def do_QUIT(self, _):
        self.answer(221, "Goodbye")
        self.ending = True

    # ---- small things ----
    def do_NOOP(self, _): self.answer(200, "Yes")
    def do_SYST(self, _): self.answer(215, "UNIX Type: L8")
    def do_ALLO(self, _): self.answer(202, "Not needed")
    def do_HELP(self, _): self.answer(214, "Files of planpi")
    def do_STRU(self, a): self.answer(200 if a.upper() == "F" else 504, "Files only")
    def do_MODE(self, a): self.answer(200 if a.upper() == "S" else 504, "Streams only")
    def do_TYPE(self, a): self.answer(200 if a[:1].upper() in ("A", "I", "L") else 504, "Files are sent as they are")
    def do_OPTS(self, a): self.answer(200 if a.upper().startswith("UTF8") else 501, "UTF-8, always")
    def do_FEAT(self, _): self.answer(211, "It can", "UTF8", "PASV", "EPSV", "SIZE", "MDTM", "REST STREAM", "TVFS", "MLST type*;size*;modify*;")
    def do_STAT(self, _): self.answer(211, "Use LIST")
    def do_PORT(self, _): self.answer(502, "Only passive connections: PASV")
    do_EPRT = do_PORT

    def do_PWD(self, _):
        self.answer(257, '"' + self.cwd.replace('"', '""') + '"')

    def do_CWD(self, a):
        shown, path = self.path(a)
        if not os.path.isdir(path):
            return self.answer(550, "There is no such folder")
        os.listdir(path)                            # whether it may be read
        self.cwd = shown
        self.answer(250, "Here")

    def do_CDUP(self, _): self.do_CWD("..")
    do_XPWD, do_XCWD, do_XCUP = do_PWD, do_CWD, do_CDUP

    def do_SIZE(self, a):
        path = self.path(a)[1]
        if os.path.isdir(path):
            return self.answer(550, "This is a folder")
        self.answer(213, str(os.stat(path).st_size))

    def do_MDTM(self, a):
        self.answer(213, "%04d%02d%02d%02d%02d%02d" % tuple(time.gmtime(os.stat(self.path(a)[1]).st_mtime)[:6]))

    def do_REST(self, a):
        if not a.isdigit() or len(a) > 9:
            return self.answer(501, "A number")
        self.rest = int(a)
        self.answer(350, "From there on")

    # ---- changing files ----
    def do_DELE(self, a):
        if self.may_write():
            os.remove(self.path(a)[1])
            self.answer(250, "Deleted")
            log(self.ip, f"{self.name} deleted {self.path(a)[1]}")

    def do_MKD(self, a):
        if self.may_write():
            shown, path = self.path(a)
            os.mkdir(path)
            self.answer(257, '"' + shown.replace('"', '""') + '"')

    def do_RMD(self, a):
        if self.may_write():
            shown, path = self.path(a)
            if shown == "/":
                return self.answer(550, "Not this one")
            os.rmdir(path)
            self.answer(250, "Deleted")

    do_XMKD, do_XRMD = do_MKD, do_RMD

    def do_RNFR(self, a):
        if self.may_write():
            shown, path = self.path(a)
            os.stat(path)
            if shown == "/":
                return self.answer(550, "Not this one")
            self.old = path
            self.answer(350, "And the new name")

    def do_RNTO(self, a):
        old, self.old = self.old, None
        if not old:
            return self.answer(503, "RNFR first")
        new = self.path(a)[1]
        os.rename(old, new)
        self.answer(250, "Done")
        log(self.ip, f"{self.name} renamed {old} to {new}")

    # ---- the connection for files ----
    def listen(self):
        self.drop_data()
        first, last = self.server.ports
        for port in range(first, last + 1):
            s = socket()
            try:
                s.bind(("0.0.0.0", port))
                s.listen(2)
                s.settimeout(0)
                self.listener = s
                return port
            except OSError:
                s.close()
        return None

    def do_PASV(self, _):
        port = self.listen()
        if port is None:
            return self.answer(425, "All ports are in use")
        ip = self.s.getsockname()[0]
        if self.ip == "10.0.2.2" and ip.startswith("10.0.2."):
            ip = "127.0.0.1"                        # the computer that runs QEMU, which leads its own ports to here
        elif self.server.address:
            ip = self.server.address
        self.answer(227, f"Entering passive mode ({ip.replace('.', ',')},{port >> 8},{port & 255})")

    def do_EPSV(self, a):
        if a.upper() == "ALL":
            return self.answer(200, "Yes")
        port = self.listen() if a in ("", "1") else None
        if port is None:
            return self.answer(425 if a in ("", "1") else 522, "Not possible")
        self.answer(229, f"Entering extended passive mode (|||{port}|)")

    def drop_data(self):
        job, self.job = self.job, None
        if job:
            job.end(False)
        for s in self.listener, self.data:
            if s:
                s.close()
        self.listener = self.data = None

    def begin(self, job):
        if not self.listener:
            job.end(False)
            return self.answer(425, "PASV first")
        self.job, job.since = job, now()
        self.answer(150, "Here it comes" if job.sends else "Send it")

    def work(self):
        """Goes on with what is on its way."""
        job = self.job
        try:
            if not self.data:
                try:
                    s, (ip, _) = self.listener.accept()
                except OSError as e:
                    if not would_wait(e):
                        raise
                    if now() - job.since > DATA_TIME // 2:
                        self.drop_data()
                        self.answer(425, "There was no connection for the file")
                    return
                if ip != self.ip:                   # somebody else, who wants to take the file away
                    s.close()
                    log(ip, "refused: tried to take over a file connection")
                    return
                s.settimeout(0)
                self.data = s
                self.listener.close()
                self.listener = None
            for _ in range(8):                      # then it is somebody else's turn
                if not job.step(self.data):
                    self.job = None
                    self.data.close()
                    self.data = None
                    job.end(True)
                    self.answer(226, "Done")
                    return
                job.since = self.seen = now()
        except OSError as e:
            if would_wait(e):
                if now() - job.since > DATA_TIME:
                    self.drop_data()
                    self.answer(426, "Nothing came any more")
                return
            self.drop_data()
            if e.errno == ENOSPC:
                self.answer(452, "There is no room for it")
            else:
                self.answer(426, "The connection for the file broke")

    def do_ABOR(self, _):
        if self.job:
            self.answer(426, "Stopped")
        self.drop_data()
        self.answer(226, "Yes")

    # ---- files ----
    def do_RETR(self, a):
        path = self.path(a)[1]
        if os.path.isdir(path):
            return self.answer(550, "This is a folder")
        f = open(path, "rb")
        f.seek(self.rest)
        self.begin(Sending(f))
        if self.job:
            log(self.ip, f"{self.name} got {path}")

    def store(self, a, start):
        """start: where in the file that is there; None: a new one takes its place when all of it has arrived."""
        if not self.may_write():
            return
        shown, path = self.path(a)
        if os.path.isdir(path):
            return self.answer(550, "This is a folder")
        self.begin(Receiving(path, start))
        if self.job:
            log(self.ip, f"{self.name} sent {path}")

    def do_STOR(self, a):
        self.store(a, self.rest or None)

    def do_APPE(self, a):
        path = self.path(a)[1]
        self.store(a, os.stat(path).st_size if os.path.exists(path) else None)

    # ---- folders ----
    def entries(self, a):
        """(name, stat) of what is in a folder, or of a file."""
        while a[:1] == "-":                         # ls -la
            a = a.partition(" ")[2].lstrip()
        path = self.path(a)[1]
        if not os.path.isdir(path):
            yield os.path.basename(path), os.stat(path)
            return
        for name in sorted(os.listdir(path)):
            try:
                yield name, os.stat(path.rstrip("/") + "/" + name)
            except OSError:
                pass                                # just deleted, or not for this user

    def lines(self, a, how):
        self.begin(Sending(None, "".join([how(name, st) + "\r\n" for name, st in self.entries(a)]).encode()))

    def do_LIST(self, a):
        today = time.time()

        def line(name, st):
            t = time.localtime(st.st_mtime)
            when = "%02d:%02d" % (t[3], t[4]) if 0 <= today - st.st_mtime + 86400 < 180 * 86400 else " %d" % t[0]
            rights = "rwxrwxr-x" if self.user.get("write") == "yes" else "r-xr-xr-x"
            return f"{'d' if st.st_mode & 0x4000 else '-'}{rights} 1 planpi planpi {st.st_size:10} {MONTHS[t[1] - 1]} {t[2]:2} {when} {name}"
        self.lines(a, line)

    def do_NLST(self, a):
        self.lines(a, lambda name, st: name)

    def facts(self, name, st):
        t = time.gmtime(st.st_mtime)
        kind = "type=dir;" if st.st_mode & 0x4000 else f"type=file;size={st.st_size};"
        return f"{kind}modify={'%04d%02d%02d%02d%02d%02d' % tuple(t[:6])}; {name}"

    def do_MLSD(self, a):
        if not os.path.isdir(self.path(a)[1]):
            return self.answer(501, "This is not a folder")
        self.lines(a, self.facts)

    def do_MLST(self, a):
        shown, path = self.path(a)
        self.answer(250, "It is", self.facts(shown, os.stat(path)))


class Sending:
    sends = True

    def __init__(self, f, data=b""):
        self.f, self.data = f, memoryview(data)

    def step(self, s):
        """Sends some; False at the end."""
        if not len(self.data):
            data = self.f.read(PIECE) if self.f else b""
            if not data:
                return False
            self.data = memoryview(data)
        self.data = self.data[s.send(self.data):]
        return True

    def end(self, ok):
        if self.f:
            self.f.close()


class Receiving:
    sends = False
    count = 0

    def __init__(self, path, start):
        self.path = self.to = path
        if start is None:
            Receiving.count += 1
            folder, name = os.path.split(path)
            self.to = f"{folder.rstrip('/')}/.upload-{Receiving.count}"
            self.f = open(self.to, "wb")
        else:
            self.f = open(path, "r+b")
            self.f.seek(min(start, os.stat(path).st_size))

    def step(self, s):
        data = s.recv(PIECE)
        if data:
            self.f.write(data)
        return bool(data)

    def end(self, ok):
        self.f.close()
        if self.to != self.path:
            if ok:
                os.replace(self.to, self.path)
            else:
                os.remove(self.to)


class Server:
    def __init__(self):
        self.sessions, self.failures, self.refused = [], {}, {}
        self.read_settings()
        self.users_seen = changes(ftp.USERS)
        self.s = socket()
        self.s.bind(("0.0.0.0", self.port))
        self.s.listen(8)

    def read_settings(self):
        self.seen, now = changes(ftp.SETTINGS), ftp.load()
        self.among = ftp.networks(now.get("allow", ""))
        port = now.get("port", "")
        self.port = int(port) if port.isdigit() and 0 < int(port) < 65536 else 21
        first, _, last = now.get("passive", "").partition("-")
        self.ports = 2130, 2139
        if first.strip().isdigit() and last.strip().isdigit() and 0 < int(first) <= int(last) < 65536:
            self.ports = int(first), int(last)
        try:
            ftp.network(now.get("address", ""))
            self.address = now["address"]
        except ValueError:
            self.address = None

    def welcome(self, s, ip):
        """Decides about a new connection, before a byte is read or written."""
        count, when = self.failures.get(ip, (0, 0))
        if count >= MAX_FAILURES and now() - when >= SHUT_OUT:
            del self.failures[ip]
            count = 0
        reason = ("not in the list of /ftp/settings" if not ftp.allowed(ip, self.among) else "too many wrong passwords" if count >= MAX_FAILURES
                  else "too many connections" if len(self.sessions) >= MAX_SESSIONS else None)
        if not reason:
            self.sessions.append(Session(self, s, ip))
            return
        s.close()
        if now() - self.refused.get(ip, -1000) > 60:            # once a minute, or somebody could fill the log
            if len(self.refused) > 200:
                self.refused.clear()
            self.refused[ip] = now()
            log(ip, "refused: " + reason)

    def look_after(self):
        """Once a second: changed settings, and those who don't say anything any more. Returns whether to go on."""
        if ftp.load("/home/settings/general").get("ftp") != "on":
            return False
        if changes(ftp.SETTINGS) != self.seen:
            self.read_settings()
        users = changes(ftp.USERS)
        for x in self.sessions[:]:
            quiet = now() - x.seen
            if not ftp.allowed(x.ip, self.among) or users != self.users_seen or not x.job and quiet > IDLE_TIME or not x.user and now() - x.begun > LOGIN_TIME:
                x.close()
        self.users_seen = users
        return True

    def run(self):
        looked = now() - 1
        while True:
            if now() != looked:
                looked = now()
                if not self.look_after():
                    return
            self.sessions = [x for x in self.sessions if x.s]
            if not self.sessions:                   # nothing to do but to wait
                self.s.settimeout(1)
                try:
                    s, (ip, _) = self.s.accept()
                except OSError:
                    continue
                self.welcome(s, ip)
                continue
            poll = select.poll()
            poll.register(self.s, select.POLLIN)
            for x in self.sessions:
                poll.register(x.s, (select.POLLIN if len(x.got) <= MAX_LINE else 0) | (select.POLLOUT if x.out else 0))
                if x.job:
                    poll.register(x.data or x.listener, select.POLLOUT if x.data and x.job.sends else select.POLLIN)
            ready = {id(item[0]): item[1] for item in poll.poll(500)}
            if id(self.s) in ready:
                self.s.settimeout(0)
                try:
                    s, (ip, _) = self.s.accept()
                    self.welcome(s, ip)
                except OSError:
                    pass
            for x in self.sessions:
                try:
                    if x.s and ready.get(id(x.s), 0) & ~select.POLLOUT:
                        x.receive()
                    if x.s:
                        x.commands()
                    if x.s and x.job:
                        x.work()
                        x.commands()
                    if x.s:
                        x.send()
                except OSError:
                    x.close()
                except MemoryError:
                    x.close()
                    log(x.ip, "out of memory")

    def close(self):
        for x in self.sessions:
            x.close()
        self.s.close()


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
        sys.exit('ftpd: /limits/bin/ftpd.py is missing. "ftp on" makes it and starts the server.')
    if ftp.load("/home/settings/general").get("ftp") != "on":
        sys.exit('ftpd: it is turned off. "ftp on" starts it.')
    try:
        server = Server()
    except OSError as e:
        sys.exit(f"ftpd: cannot start: {e}")
    try:
        server.run()
    finally:
        server.close()
