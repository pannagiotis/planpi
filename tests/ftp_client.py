"""The FTP window: against a server on this computer that can also do things wrong, against Plan Π's own, and over SFTP."""
import hashlib, os, random, re, shutil, socket, ssl, subprocess, sys, tempfile, threading, time

from far import SFTP
from smoke import VM, check
from ssh import ME, SSHD, Real, answer

PASSWORD = "secret päss"


class Server:
    """FTP for a folder. mode: words that say how it behaves."""

    def __init__(self, folder, context=None, mode=""):
        self.folder, self.context, self.mode = os.path.realpath(folder), context, set(mode.split())
        self.told, self.reused, self.cut = [], [], 0
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self.wait, daemon=True).start()

    def wait(self):
        while True:
            try:
                s = self.sock.accept()[0]
            except OSError:
                return
            threading.Thread(target=self.serve, args=(s,), daemon=True).start()

    def serve(self, s):
        try:
            Talk(self, s).run()
        except (OSError, ssl.SSLError, ValueError):
            pass
        finally:
            s.close()

    def close(self):
        self.sock.close()


class Talk:
    def __init__(self, server, s):
        self.server, self.s, self.f = server, s, None
        self.cwd, self.rest, self.old, self.secret, self.protected, self.user, self.ok, self.listener = "/", 0, None, False, False, None, False, None

    def has(self, word):
        return word in self.server.mode

    def say(self, text):
        self.s.sendall((text + "\r\n").encode())

    def real(self, name):
        path = os.path.normpath(os.path.join("/", self.cwd, name))
        return path, self.server.folder + path

    def encrypt(self, s):
        return self.server.context.wrap_socket(s, server_side=True)

    def run(self):
        if self.has("implicit"):
            self.s, self.secret = self.encrypt(self.s), True
        self.say("220-Hello\r\n 220 not yet\r\n220 there")
        self.f = self.s.makefile("rb")
        while line := self.f.readline():
            word, _, a = line.decode().rstrip("\r\n").partition(" ")
            self.server.told.append((word, a, self.secret))
            if not self.ok and word not in ("USER", "PASS", "AUTH", "FEAT"):
                self.say("530 Who?")
            elif self.command(word, a) == "end":
                return

    def data(self):
        self.listener.settimeout(10)
        d = self.listener.accept()[0]
        self.listener.close()
        self.say("150 now")
        if self.protected:
            d = self.encrypt(d)
            self.server.reused.append(d.session_reused)
            if not d.session_reused:
                d.close()
                self.say("522 the session must be the same")
                raise OSError
        return d

    def end(self, d):
        if self.protected:
            try:
                d.unwrap()
            except OSError:
                pass
        d.close()

    def command(self, word, a):
        say, has = self.say, self.has
        shown, path = self.real(a)
        if word == "AUTH":
            if not self.server.context:
                return say("502 no")
            if has("early"):
                self.s.sendall(b"234 yes\r\n230 come in\r\n")
            else:
                say("234 yes")
            self.s, self.secret = self.encrypt(self.s), True
            self.f = self.s.makefile("rb")
        elif word == "USER":
            self.user = a
            say("331 and?")
        elif word == "PASS":
            self.ok = (self.user, a) in (("ann", PASSWORD), ("anonymous", "anonymous@"))
            say("230-a\r\n230 in" if self.ok else "530 wrong")
        elif word == "PBSZ":
            say("200 ok")
        elif word == "PROT":
            if has("open"):
                return say("534 no")
            self.protected = a == "P"
            say("200 ok")
        elif word == "FEAT":
            say("211-can\r\n UTF8\r\n" + ("" if has("old") else " REST STREAM\r\n MLST type*;size*;modify*;\r\n") + "211 end")
        elif word in ("OPTS", "TYPE", "NOOP"):
            say("200 ok")
        elif word == "PWD":
            say(f'257 "{self.cwd}" here')
        elif word == "CWD":
            if not os.path.isdir(path):
                return say("550 no such folder")
            self.cwd = shown
            say("250 ok")
        elif word == "EPSV" and has("old"):
            say("500 what?")
        elif word in ("EPSV", "PASV"):
            self.listener = socket.create_server(("127.0.0.1", 0))
            p = self.listener.getsockname()[1]
            say(f"229 ok (|||{p}|)" if word == "EPSV" else f"227 ok (10,9,8,7,{p >> 8},{p & 255})")      # an address that leads nowhere
        elif word == "REST":
            self.rest = int(a)
            say("350 ok")
        elif word in ("LIST", "MLSD"):
            if has("evil"):
                out = "type=file;size=3; ../../../evil\r\ntype=file;size=3; /home/evil\r\ntype=file;size=3; ..\r\ntype=dir; .\r\ntype=file;size=x; a\x07b\r\nnonsense\r\n;;;\r\ntype=file;size=3;modify=99999999999999; good\r\ntype=file;size=3; good\r\n"
            else:
                out = ""
                for n in sorted(os.listdir(self.server.folder + self.cwd)):
                    full = f"{self.server.folder}{self.cwd}/{n}"
                    st = os.lstat(full)
                    kind = "l" if os.path.islink(full) else "d" if os.path.isdir(full) else "-"
                    if word == "MLSD":
                        out += f"type={ {'l': 'OS.unix=slink', 'd': 'dir', '-': 'file'}[kind]};size={st.st_size};modify={time.strftime('%Y%m%d%H%M%S', time.gmtime(st.st_mtime))}; {n}\r\n"
                    else:
                        out += f"{kind}rw-r--r--   1 ann users {st.st_size:9} {time.strftime('%b %d %H:%M', time.localtime(st.st_mtime))} {n}" + (" -> x" if kind == "l" else "") + "\r\n"
            d = self.data()
            d.sendall(out.encode())
            self.end(d)
            say("226 done")
        elif word == "SIZE":
            say(f"213 {os.stat(path).st_size}" if os.path.isfile(path) and not has("old") else "550 no")
        elif word == "RETR":
            if not os.path.isfile(path):
                return say("550 no such file")
            d, start, self.rest = self.data(), self.rest, 0
            with open(path, "rb") as f:
                f.seek(start)
                body = f.read()
            if has("breaks") and self.server.cut < 2:
                self.server.cut += 1
                d.sendall(body[:150000])
                time.sleep(0.3)
                d.close()
                self.s.close()
                return "end"
            if has("short"):
                body = body[:-1]
            for i in range(0, len(body), 65536):
                d.sendall(body[i:i + 65536])
                time.sleep(0.4 if has("slow") else 0)
            self.end(d)
            say("226 done")
        elif word == "STOR":
            d, start, self.rest = self.data(), self.rest, 0
            with open(path, "r+b" if start else "wb") as f:
                f.seek(start)
                got = 0
                while True:
                    x = d.recv(65536)
                    if not x:
                        break
                    f.write(x)
                    got += len(x)
                    time.sleep(0.2 if has("slow") else 0)
                    if has("breaks") and self.server.cut < 2 and got > 150000:
                        self.server.cut += 1
                        f.flush()
                        d.close()
                        self.s.close()
                        return "end"
            self.end(d)
            say("226 done")
        elif word in ("MKD", "RMD", "DELE"):
            try:
                {"MKD": os.mkdir, "RMD": os.rmdir, "DELE": os.remove}[word](path)
                say("250 ok" if word != "MKD" else f'257 "{shown}" ok')
            except OSError as e:
                say(f"550 {e.strerror}")
        elif word == "RNFR":
            self.old = path
            say("350 ok")
        elif word == "RNTO":
            os.rename(self.old, path)
            say("250 ok")
        else:
            say("502 no")


def certificate(folder, name, *more):
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", "30", "-subj", "/CN=" + name,
                    "-keyout", f"{folder}/{name}.key", "-out", f"{folder}/{name}.pem", *more], check=True, capture_output=True)
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    c.load_cert_chain(f"{folder}/{name}.pem", f"{folder}/{name}.key")
    der = ssl.PEM_cert_to_DER_cert(open(f"{folder}/{name}.pem").read())
    return c, hashlib.sha256(der).hexdigest()


class Window:
    def __init__(self, vm):
        self.vm = vm

    def out(self, command):
        text = self.vm.run(command)
        if "Traceback" in text:
            print(text)
        return text.encode("latin1", "replace").decode("utf-8", "replace").replace("\r", "").split("\n", 1)[1].rsplit("planpi:", 1)[0]

    def until(self, what, command, pattern, tries=60):
        for _ in range(tries):
            text = command() if callable(command) else self.out(command)
            if re.search(pattern, text, re.S):
                break
            time.sleep(0.3)
        check("ftp client: " + what, re.search(pattern, text, re.S), text)
        return text

    def part(self, name, window="FTP"):
        return self.out(f"cat '/windows/{window}/{name}/contents'")

    def event(self, line, window="FTP"):
        self.vm.run(f"python -c \"import planpi; planpi.append('/windows/{window}/events', '{line}' + chr(10))\"")

    def fill(self, **parts):
        for name, value in parts.items():
            self.vm.run(f"python -c \"import window; window.change('/windows/FTP/{name}', '{value}')\"")

    def rows(self, side):
        return [r.split("\t") for r in self.part(side + " files").partition("\n\n")[2].strip("\n").split("\n")]

    def select(self, side, *names):
        rows = [r[1] for r in self.rows(side)]
        self.vm.run(f"python -c \"import window; window.change('/windows/FTP/{side} files', selected='{' '.join(str(rows.index(n)) for n in names)}')\"")

    def dialogs(self):
        return [n for n in re.findall(r"folder +([^\n]+)/", self.out("ls /windows")) if n not in ("FTP", "Terminal", "Editor")]

    def asked(self, what, pattern, button=None):
        """A window with this text comes, and its button is clicked."""
        for _ in range(60):
            names = self.dialogs()
            if names:
                break
            time.sleep(0.3)
        text = self.part("a text", names[0]) if names else self.part("at") + self.part("state")
        check("ftp client: " + what, names and re.search(pattern, text, re.S), text)
        time.sleep(0.3)
        self.event("click " + (button or "OK"), names[0])
        for _ in range(30):
            if names[0] not in self.dialogs():
                return text
            time.sleep(0.2)
        check("ftp client: the question goes", False, names)

    def connect(self, port, kind=0, user="ann", password=PASSWORD):
        self.fill(host=f"10.0.2.2:{port}", user=user, password=password)
        self.event(f"menu {kind} kind")
        self.event("click connect")

    def disconnect(self):
        self.event("click connect")
        self.until("disconnected", lambda: self.part("connect") + self.part("state"), "\n\nConnect.*Not connected")

    def shot(self, name):
        if "SHOTS" in os.environ:
            from desktop import Mouse
            Mouse(self.vm).pixels()
            shutil.copy(self.vm.tmp.name + "/screen.ppm", f"{os.environ['SHOTS']}/{name}.ppm")


def ftp_client(kernel):
    from ftp import free_ports
    first = free_ports(6)
    with tempfile.TemporaryDirectory() as folder:
        vm = VM(kernel, "128M", extra=("-nic", "user,model=e1000"))
        try:
            use(vm, Window(vm), folder)
        finally:
            vm.close()


def use(vm, w, folder):
    top = folder + "/top"
    os.makedirs(top + "/docs/deep")
    big = random.Random(3).randbytes(700000)
    for name, data in {"big.bin": big, "Καλημέρα.txt": "γεια".encode(), "empty": b"", "docs/a": b"aaa", "docs/deep/b c": b"bbb"}.items():
        with open(f"{top}/{name}", "wb") as f:
            f.write(data)
    os.symlink("docs", top + "/link")
    context, print_ = certificate(folder, "home")
    other, other_print = certificate(folder, "other")
    known, _ = certificate(folder, "10.0.2.2", "-addext", "subjectAltName=IP:10.0.2.2")
    vm.run("mkdir /home/x")
    vm.run("write /home/x/mine.txt my text")
    vm.put("/home/x/make.py", "import os\nos.mkdir('/home/x/tree')\nos.mkdir('/home/x/tree/sub')\nopen('/home/x/tree/one', 'w').write('1')\nopen('/home/x/tree/sub/two', 'w').write('22')\n"
           "open('/home/x/large', 'wb').write(bytes(range(256)) * 2500)\n")
    vm.run("python /home/x/make.py")
    vm.run("write /secret nobody")
    vm.run("desktop")
    time.sleep(1.5)
    vm.run("/apps/FTP.py &")
    w.until("starts", "ls /windows", "FTP/")
    time.sleep(1)
    w.fill(**{"a folder": "/home/x"})
    w.event("enter a folder")
    w.until("shows the files here", lambda: w.part("a files"), "tree.*mine.txt\t")

    # with TLS, and a certificate nobody knows
    server = Server(top, context)
    w.fill(host="nonsense here")
    w.event("click connect")
    w.asked("a server that is none", "Which server")
    w.connect(server.port)
    text = w.asked("asks about the certificate", "can't prove who it is", "Cancel")
    shown = "".join(re.findall(r"\b[0-9A-F]{2}\b", text.partition("say:")[2])).lower()
    check("ftp client: shows its fingerprint", shown == print_, (shown, print_))
    time.sleep(1)
    check("ftp client: no password before that", not any(t[0] in ("USER", "PASS") for t in server.told), server.told)
    w.connect(server.port)
    w.asked("asks again", "can't prove who it is", "Yes, trust it")
    w.until("connects", lambda: w.part("state"), r"color: green\n.*ann at 10.0.2.2, encrypted \(TLSv1.3")
    w.until("shows the server's files", lambda: w.part("b files"), "docs.*link \\(link\\).*big.bin\t683.6 KB")
    w.shot("ftp")
    check("ftp client: only encrypted", all(t[2] for t in server.told if t[0] != "AUTH"), server.told)
    known_file = w.out(f"cat /home/ftp/servers/ann@10.0.2.2:{server.port}")
    check("ftp client: remembers the server, not the password", print_ in known_file and "kind: tls" in known_file and "secret" not in w.out("grep -r secret /home/ftp"), known_file)
    check("ftp client: nor in the window", "ss" not in w.part("password").partition("\n\n")[2])
    out = vm.run("ps")
    check("ftp client: who talks to the server is limited", re.search(r"ftpc.py", out) and "limited" in vm.run("cat /proc/" + re.search(r"(\d+)[^\n]*ftpc.py", out)[1] + "/status"), out)

    w.select("b", "big.bin", "Καλημέρα.txt", "empty")
    w.event("click get")
    w.until("gets files", lambda: w.part("at"), "Got: 3 files")
    vm.put("/sum.py", "import sys, hashlib\nprint('sum', hashlib.sha256(open(' '.join(sys.argv[1:]), 'rb').read()).hexdigest())\n")
    check("ftp client: just as they were", hashlib.sha256(big).hexdigest() in w.out("python /sum.py /home/x/big.bin") and "γεια" in w.out("cat /home/x/Καλημέρα.txt") and "empty" in w.out("ls /home/x"))
    check("ftp client: in the session of the commands", server.reused and all(server.reused), server.reused)
    w.select("b", "docs")
    w.event("click get")
    w.until("gets a folder", lambda: w.part("at"), "Got: 2 files")
    check("ftp client: with all that is in it", "bbb" in w.out("cat '/home/x/docs/deep/b c'") and "aaa" in w.out("cat /home/x/docs/a"))
    w.select("a", "tree", "large", "mine.txt")
    w.event("click send")
    w.until("sends files and folders", lambda: w.part("at"), "Sent: 4 files")
    check("ftp client: complete", open(top + "/large", "rb").read() == bytes(range(256)) * 2500 and open(top + "/tree/sub/two").read() == "22" and open(top + "/mine.txt").read().strip() == "my text")
    w.until("and shows them there", lambda: w.part("b files"), "tree.*mine.txt")
    vm.run("write /home/x/mine.txt changed")
    time.sleep(1.5)
    w.select("a", "mine.txt")
    w.event("click send")
    w.asked("asks before it replaces there", "mine.txt is there already, on the.server", "Skip")
    w.until("Skip", lambda: w.part("at"), "Sent: 0")
    check("ftp client: leaves it", open(top + "/mine.txt").read().strip() == "my text")
    w.select("b", "mine.txt")
    w.event("click get")
    w.asked("and here", "mine.txt is there already, here", "Replace")
    w.until("Replace", lambda: w.part("at"), "Got: 1 file$|Got: 1 file\n")
    check("ftp client: replaces it", "my text" in w.out("cat /home/x/mine.txt"))
    w.event("open 1 b files")
    w.until("follows a link to a folder", lambda: w.part("b folder") + w.part("b files"), "/link\\s*\n?.*deep.*\ta\t")
    w.event("click b Up")
    w.until("back", lambda: w.part("b files"), "big.bin")
    w.event("open 0 b files")
    w.until("goes into a folder", lambda: w.part("b folder") + w.part("b files"), "/docs.*deep.*\ta\t")
    w.event("click b Up")
    w.until("and up", lambda: w.part("b folder"), "\n\n/\n?$")
    w.event("click b New folder")
    w.until("asks for a name", "ls /windows", "New folder/")
    vm.run("python -c \"import window; window.change('/windows/New folder/field', 'made')\"")
    w.event("click OK", "New folder")
    w.until("makes a folder", lambda: str(os.path.isdir(top + "/made")), "True")
    w.until("selects it", lambda: w.part("b files"), "selected: \\d+\n.*made")
    w.event("click b Rename")
    w.until("Rename", "ls /windows", "Rename/")
    vm.run("python -c \"import window; window.change('/windows/Rename/field', 'called')\"")
    w.event("click OK", "Rename")
    w.until("renames", lambda: str(os.path.isdir(top + "/called")), "True")
    time.sleep(1)
    w.select("b", "called", "tree")
    w.event("click b Delete")
    w.asked("asks before it deletes, and says where", "ON THE SERVER 10.0.2.2.*called.*tree", "Delete")
    w.until("deletes folders", lambda: str(os.path.exists(top + "/called") or os.path.exists(top + "/tree")), "False")
    opened(vm, w, top)
    w.fill(**{"b folder": "/nowhere"})
    w.event("enter b folder")
    w.asked("a folder that isn't there", "o such folder")
    w.disconnect()
    server.close()

    # the certificate changes; the password must not go there
    server = Server(top, other)
    vm.run(f"mv /home/ftp/servers/ann@10.0.2.2:{known_port(w)} /home/ftp/servers/ann@10.0.2.2:{server.port}")
    w.connect(server.port)
    w.asked("warns if the certificate has changed", "HAS CHANGED", "Cancel")
    time.sleep(1)
    check("ftp client: and doesn't log in", not any(t[0] in ("USER", "PASS") for t in server.told), server.told)
    server.close()

    # one that is known by an authority
    vm.put("/ca.pem", open(folder + "/10.0.2.2.pem").read())
    vm.run("cat /ca.pem >> /lib/certificates.pem")
    server = Server(top, known, "implicit slow")
    w.connect(server.port, 1, password="wrong")
    w.asked("a wrong password", "rong")
    check("ftp client: is tried once", sum(t[0] == "PASS" for t in server.told) == 1)
    w.connect(server.port, 1)
    w.until("TLS from the start, a certificate that is known", lambda: w.part("state"), "encrypted")
    w.until("its files", lambda: w.part("b files"), "large")
    w.select("b", "large")
    vm.run("rm /home/x/large")
    w.event("click get")
    w.until("shows how far it is", lambda: w.part("at"), r"Getting large: .* of 625.0 KB, \d+%")
    w.event("click stop")
    w.until("Stop", lambda: w.part("at") + w.out("ls /home/x"), "^(?!.*large).*Stopped|Stopped(?!.*  large)")
    time.sleep(4)
    w.until("and goes on afterwards", lambda: w.part("b files"), "large")
    w.select("b", "docs")
    w.event("open 0 b files")
    w.until("with other things", lambda: w.part("b folder"), "/docs")
    w.disconnect()
    server.close()

    # connections that break
    server = Server(top, known, "breaks")
    w.connect(server.port)
    w.until("another server", lambda: w.part("b files"), "big.bin")
    vm.run("rm /home/x/big.bin")
    w.select("b", "big.bin")
    w.event("click get")
    w.until("goes on when the connection breaks", lambda: w.part("at"), "Got: 1 file", 120)
    check("ftp client: and has all of it", hashlib.sha256(big).hexdigest() in w.out("python /sum.py /home/x/big.bin") and server.cut == 2 and any(t[0] == "REST" and int(t[1]) >= 100000 for t in server.told), server.told[-20:])
    server.cut = 0
    os.remove(top + "/big.bin")
    w.event("click b Up")
    w.event("menu 7 b files")
    w.until("it is gone there", lambda: w.part("b files"), "^(?!.*big.bin)")
    w.select("a", "big.bin")
    w.event("click send")
    w.until("also when sending", lambda: w.part("at"), "Sent: 1 file", 120)
    check("ftp client: all of it, too", open(top + "/big.bin", "rb").read() == big and server.cut == 2 and sum(t[0] == "REST" and int(t[1]) >= 100000 for t in server.told) >= 4, server.told[-12:])
    w.disconnect()
    server.close()

    # without encryption, and an old server
    server = Server(top, None, "old")
    w.connect(server.port)
    w.asked("a server that can't encrypt", "This server can't encrypt.*Everybody", "Cancel")
    time.sleep(1)
    check("ftp client: gets no password without a word", not any(t[0] in ("USER", "PASS") for t in server.told), server.told)
    w.connect(server.port)
    w.asked("asks again", "can't encrypt", "Connect anyway")
    w.until("says that it isn't encrypted", lambda: w.part("state"), "color: red.*NOT ENCRYPTED")
    w.until("lists of old servers", lambda: w.part("b files"), "docs.*link \\(link\\).*big.bin\t683.6 KB\t\\d\\d.\\d\\d.\\d\\d.*Καλημέρα.txt")
    vm.run("rm /home/x/big.bin")
    w.select("b", "big.bin")
    w.event("click get")
    w.until("goes to the server, not where it says", lambda: w.part("at"), "Got: 1 file")
    check("ftp client: also that is complete", hashlib.sha256(big).hexdigest() in w.out("python /sum.py /home/x/big.bin"))
    w.select("a", "large" if "  large" in w.out("ls /home/x") else "make.py")
    w.event("click send")
    w.until("and sends", lambda: w.part("at"), "Sent: 1 file")
    w.disconnect()
    server.close()

    # servers that lie
    server = Server(top, known, "evil")
    w.connect(server.port)
    w.until("strange names are left out", lambda: w.part("b files"), "good")
    check("ftp client: all of them", [r[1] for r in w.rows("b")] == ["good"], w.rows("b"))
    w.disconnect()
    server.close()
    server = Server(top, known, "short")
    w.connect(server.port)
    w.until("one that leaves something out", lambda: w.part("b files"), "big.bin")
    vm.run("rm /home/x/docs/a")
    w.fill(**{"a folder": "/home/x/docs"})
    w.event("enter a folder")
    w.select("b", "mine.txt")
    w.event("click get")
    w.asked("isn't believed", "mine.txt: The connection broke.*Only a.part", "Stop")
    check("ftp client: and nothing half is kept", "mine.txt" not in w.out("ls /home/x/docs"))
    w.disconnect()
    server.close()
    server = Server(top, known, "early")
    w.connect(server.port)
    w.asked("something before the encryption", "before the encryption begins|no secure connection|isn't FTP|broke")
    check("ftp client: no password then", not any(t[0] == "PASS" for t in server.told), server.told)
    server.close()
    server = Server(top, known, "open")
    w.connect(server.port)
    w.asked("one that wouldn't encrypt files", "without encryption, so nothing is.sent")
    server.close()
    vm.put("/limits.py", "import planpi, os\nt = [t for t in planpi.tasks() if t[1] == 'ftpc.py']\nprint('left', len(t), os.path.exists('/tmp/ftp') and os.listdir('/tmp/ftp'))\n")
    w.until("nothing is left running", "python /limits.py", r"left 0 (\[\]|False)")

    # SFTP
    if SSHD and SFTP:
        sftp(vm, w, folder)
    w.event("close")
    w.until("closes", "ls /windows", "^(?!.*FTP)")
    check("ftp client: no traceback", "Traceback" not in "\n".join(vm.text(r) for r in range(25)) if hasattr(vm, "text") else True)


def opened(vm, w, top):
    """Open and Edit: what the program saves goes back to the server."""
    def save(text):
        """As the Editor does it."""
        files = re.findall(r"file: (/tmp/server-files/\S+)", w.out("cat '/windows/Editor/contents'"))
        vm.run(f"python -c \"import planpi; planpi.replace('{files[0]}', None, '{text}')\"")
    page = "<?php\n$a = 'x'; // note\nif (true) echo $a;\n?>\n<p class='b'>hi</p>\n"
    with open(top + "/index.php", "w") as f:
        f.write(page)
    with open(top + "/bad.txt", "wb") as f:
        f.write(b"\xff\xfe\x00")
    w.event("click b Up")
    time.sleep(1)
    w.event("menu 7 b files")
    w.until("a new file there", lambda: w.part("b files"), "index.php")
    w.select("b", "bad.txt")
    w.event("click b Edit")
    w.asked("what is no text isn't edited", "This is not a text: bad.txt")
    w.select("b", "index.php")
    w.event("click b Edit")
    w.until("edits a file of the server", "cat /windows/Editor/contents /windows/Editor/text/contents", "index.php.*echo")
    w.until("says what happens then", lambda: w.part("at"), "goes back to the server")
    text = w.until("PHP in colors", "cat /windows/Editor/status/contents", "PHP")
    w.shot("ftp-edit")
    w.event("click b Edit")
    w.until("the same file again", lambda: w.part("at"), "open already")
    check("ftp client: in the window that it has", w.out("ls /windows").count("Editor") == 1)
    vm.keys("ctrl-end", "e", "n", "d", "ctrl-s")
    w.until("saved in the Editor, it is on the server", lambda: open(top + "/index.php").read(), "end$")
    check("ftp client: all of it", open(top + "/index.php").read() == page + "end", open(top + "/index.php").read())
    w.until("and says so", lambda: w.part("at"), "index.php is saved on the server")
    save("second")
    w.until("the next time, too, without a question", lambda: open(top + "/index.php").read(), "^second$")
    w.until("says so again", lambda: w.part("at"), "index.php is saved on the server")
    time.sleep(1)
    with open(top + "/index.php", "w") as f:
        f.write("of somebody else")
    save("third")
    w.asked("somebody else has changed it", "index.php was changed on the server", "Not now")
    w.until("then it stays", lambda: w.part("at"), "NOT on the server")
    check("ftp client: as it was", open(top + "/index.php").read() == "of somebody else")
    save("fourth")
    w.asked("asks again", "index.php was changed on the server", "Replace")
    w.until("and replaces it", lambda: open(top + "/index.php").read(), "^fourth$")
    w.until("is done", lambda: w.part("at"), "index.php is saved on the server")
    w.event("close")
    w.asked("warns before it closes", "Still open in another window: index.php", "Go on")
    w.event("close", "Editor")
    w.until("a question of the Editor, or none", "ls /windows", "^(?!.*Editor/)")
    time.sleep(2.5)
    w.until("the copy goes with it", "ls /tmp/server-files/*", "^(?!.*  1/)")
    w.select("b", "docs")
    w.event("click b Open")
    w.until("Open goes into a folder", lambda: w.part("b folder"), "/docs")
    w.event("click b Up")
    w.until("and back", lambda: w.part("b files"), "index.php")
    w.select("a", "mine.txt")
    w.event("click a Edit")
    w.until("files here, too", "cat /windows/Editor/contents", "file: /home/x/mine.txt")
    w.event("close", "Editor")
    os.remove(top + "/bad.txt")
    w.event("menu 7 b files")
    time.sleep(1)


def known_port(w):
    return re.search(r"ann@10.0.2.2:(\d+)", w.out("ls /home/ftp/servers"))[1]


def sftp(vm, w, folder):
    home = folder + "/home"
    os.makedirs(home + "/stuff")
    with open(home + "/there.txt", "w") as f:
        f.write("over ssh")
    with open(folder + "/run", "w") as f:
        f.write(f"#!/bin/bash\nexport HOME={home}\ncd $HOME\nexec /bin/bash --norc --noprofile -c \"$SSH_ORIGINAL_COMMAND\"\n")
    os.chmod(folder + "/run", 0o755)
    server = Real(folder, "ed25519", f"Subsystem sftp {SFTP}")
    try:
        vm.send("ssh-keygen")
        out = answer(vm, "none: ", "") + vm.prompt()
        with open(folder + "/authorized", "w") as f:
            f.write(re.search(r"ssh-ed25519 \S+ planpi", out)[0] + "\n")
        w.connect(server.port, 2, ME, "")
        for _ in range(60):
            text = vm.admin("cat '/windows/ssh/a text/contents'")
            if "right server" in text:
                break
            time.sleep(0.3)
        check("ftp client: SFTP asks whether it is the right server", server.print[:20] in text, text)
        time.sleep(0.5)
        vm.keys("y", "e", "s", "ret")
        w.until("SFTP", lambda: w.part("state") + w.part("b files"), "encrypted \\(SSH\\).*stuff.*there.txt")
        w.select("b", "there.txt")
        w.event("click get")
        w.until("gets a file over ssh", lambda: w.part("at") + w.out("cat /home/x/docs/there.txt"), "Got: 1 file.*over ssh")
        w.select("b", "there.txt")
        w.event("click b Edit")
        w.until("edits over ssh", "cat /windows/Editor/contents /windows/Editor/text/contents", "there.txt.*over ssh")
        for text in "one", "two":                   # the second time without a question
            vm.keys("ctrl-a", *text, "ctrl-s")
            w.until("saves over ssh", lambda: open(home + "/there.txt").read(), f"^{text}$")
            w.until("says so", lambda: w.part("at"), "saved on the server")
        w.event("close", "Editor")
        w.select("a", "deep")
        w.event("click send")
        w.until("sends a folder over ssh", lambda: w.part("at"), "Sent: 1 file")
        check("ftp client: SFTP, complete", open(home + "/deep/b c").read() == "bbb")
        time.sleep(1)
        w.select("b", "deep")
        w.event("click b Delete")
        w.asked("deletes over ssh", "ON THE SERVER", "Delete")
        w.until("the folder", lambda: str(os.path.exists(home + "/deep")), "False")
        w.disconnect()
        w.until("far has ended", "ls /far", "^(?!.*ftp-)")
    finally:
        server.close()


if __name__ == "__main__":
    ftp_client(sys.argv[1])
