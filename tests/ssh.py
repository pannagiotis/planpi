"""ssh: against a real OpenSSH server on this computer, with keys and a home folder of its own, and against a server that lies."""
import base64, getpass, hashlib, os, re, shutil, socket, struct, subprocess, sys, tempfile, threading, time
from cryptography.hazmat.primitives.asymmetric import ed25519, x25519
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag
from smoke import VM, check

ME = getpass.getuser()
SSHD = next((p for p in ("/usr/sbin/sshd", "/usr/bin/sshd") if os.path.exists(p)), None)
USUAL = {"/": "slash", " ": "spc", "\n": "ret", ".": "dot", "-": "minus", ":": "shift-semicolon", ";": "semicolon", "=": "equal"}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Real:
    """sshd, without root: only for the user who runs the tests, only on 127.0.0.1, and in a temporary home."""

    def __init__(self, folder, kind, extra="", bits=None):
        self.port, self.folder = free_port(), folder
        key = f"{folder}/host-{kind}{bits or ''}"
        if not os.path.exists(key):
            subprocess.run(["ssh-keygen", "-q", "-t", kind, "-N", "", "-f", key] + (["-b", str(bits)] if bits else []), check=True)
        self.print = subprocess.run(["ssh-keygen", "-lf", key + ".pub"], capture_output=True, text=True).stdout.split()[1]
        conf = f"{folder}/conf-{self.port}"
        with open(conf, "w") as f:
            f.write(f"Port {self.port}\nListenAddress 127.0.0.1\nHostKey {key}\nAuthorizedKeysFile {folder}/authorized\nPidFile none\nStrictModes no\nUsePAM no\n"
                    f"PasswordAuthentication no\nKbdInteractiveAuthentication no\nForceCommand {folder}/run\nPermitUserRC no\nPrintMotd no\nPrintLastLog no\nAcceptEnv LANG\nPerSourcePenalties no\n{extra}\n")
        self.log = open(f"{folder}/log-{self.port}", "w")
        self.p = subprocess.Popen([SSHD, "-D", "-e", "-f", conf], stderr=self.log)
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", self.port), 1).close()
                break
            except OSError:
                time.sleep(0.1)

    def close(self):
        self.p.terminate()
        self.p.wait()
        self.log.close()


# ---- a server of our own, that can do things wrong ----
def s(b):
    b = b.encode() if isinstance(b, str) else b
    return struct.pack(">I", len(b)) + b


class Fake:
    def __init__(self, wrong=None, ways="password", key=None):
        self.wrong, self.ways = wrong, ways
        self.key = key or ed25519.Ed25519PrivateKey.generate()
        self.seen = []
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def close(self):
        self.sock.shutdown(socket.SHUT_RDWR)        # this ends accept(), too
        self.sock.close()
        time.sleep(0.2)

    def serve(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            c.settimeout(60)
            try:
                self.talk(c)
            except (OSError, EOFError, InvalidTag, struct.error, AssertionError) as e:
                self.seen.append(type(e).__name__)
            finally:
                c.close()

    def read(self, n):
        data = b""
        while len(data) < n:
            more = self.c.recv(n - len(data))
            if not more:
                raise EOFError
            data += more
        return data

    def send(self, payload):
        block = 16 if self.out else 8
        padding = -(1 + len(payload) + (0 if self.out else 4)) % block
        padding += block * (padding < 4)
        plain = bytes([padding]) + payload + bytes(padding)
        head = struct.pack(">I", len(plain))
        if self.out:
            key, iv = self.out
            plain = AESGCM(key).encrypt(iv, plain, head)
            self.out = key, iv[:4] + struct.pack(">Q", struct.unpack(">Q", iv[4:])[0] + 1)
        self.c.sendall(head + plain)

    def get(self):
        head = self.read(4)
        n = struct.unpack(">I", head)[0]
        if self.into:
            key, iv = self.into
            plain = AESGCM(key).decrypt(iv, self.read(n + 16), head)
            self.into = key, iv[:4] + struct.pack(">Q", struct.unpack(">Q", iv[4:])[0] + 1)
        else:
            plain = self.read(n)
        return plain[1:n - plain[0]]

    def talk(self, c):
        self.c, self.out, self.into, wrong = c, None, None, self.wrong
        if wrong == "not ssh":
            c.sendall(b"HTTP/1.1 400 Bad\r\n" * 2000)
            return
        if wrong == "old":
            c.sendall(b"SSH-1.5-old\r\n")
            return
        version = b"SSH-2.0-Fake"
        c.sendall(b"Welcome to \x1b[31mthis\r\n" + version + b"\r\n")
        theirs = b""
        while not theirs.endswith(b"\n"):
            theirs += self.read(1)
        theirs = theirs.strip()
        if wrong == "length":
            c.sendall(b"\xff\xff\xff\xf0" + bytes(100))
            return
        if wrong == "ignore first":
            self.send(b"\x02" + s("x"))
        strict = ",kex-strict-s-v00@openssh.com"
        cipher = "aes256-ctr" if wrong == "ciphers" else "aes256-gcm@openssh.com"
        lists = ["curve25519-sha256" + strict, "ssh-ed25519", cipher, cipher, "hmac-sha2-256", "hmac-sha2-256", "none", "none", "", ""]
        ours = b"\x14" + os.urandom(16) + b"".join(s(x) for x in lists) + bytes(5)
        if wrong == "cut":
            ours = ours[:60]
        self.send(ours)
        his = self.get()
        self.seen.append(his)
        public = self.get()[5:]
        if wrong == "ignore":
            self.send(b"\x02" + s("x"))
        mine = x25519.X25519PrivateKey.generate()
        point = mine.public_key().public_bytes_raw()
        if wrong == "zero":
            point = bytes(32)
            shared = bytes(32)
        else:
            shared = mine.exchange(x25519.X25519PublicKey.from_public_bytes(public))
        shared = shared.lstrip(b"\0")
        shared = s(b"\0" + shared if shared and shared[0] & 128 else shared)
        blob = s("ssh-ed25519") + s(self.key.public_key().public_bytes_raw())
        h = hashlib.sha256(s(theirs) + s(version) + s(his) + s(ours) + s(blob) + s(public) + s(point) + shared).digest()
        signature = self.key.sign(h if wrong != "signature" else b"something else")
        self.send(b"\x1f" + s(blob) + s(point) + s(s("ssh-ed25519") + s(signature)))
        self.send(b"\x15")
        key = lambda letter, n: hashlib.sha256(shared + h + letter + h).digest()[:n]
        self.out = key(b"D", 32), key(b"B", 12)
        while self.get() != b"\x15":
            pass
        self.into = key(b"C", 32), key(b"A", 12)
        p = self.get()
        self.send(b"\x06" + p[1:])
        if wrong == "tamper":
            self.out = self.out[0], bytes(12)
        self.log_in()
        self.session()

    def log_in(self):
        self.send(b"\x35" + s("Hello \x1b]0;evil\x07\x1b[2J from the fake\n") + s(""))
        ways = self.ways.split("+")             # one after the other
        while ways:
            p = self.get()
            assert p[0] == 50
            at = 1
            parts = []
            for _ in range(3):
                n = struct.unpack(">I", p[at:at + 4])[0]
                parts.append(p[at + 4:at + 4 + n].decode())
                at += 4 + n
            method, right = parts[2], False
            if method == "password" == ways[0]:
                typed = p[at + 5:].decode()
                self.seen.append(typed)
                right = typed == "pass Ωord"
            elif method == "keyboard-interactive" == ways[0]:
                self.send(b"\x3c" + s("Token") + s("") + s("") + struct.pack(">I", 2) + s("Name: ") + b"\1" + s("Code: ") + b"\0")
                p = self.get()
                self.seen.append(p)
                right = p == b"\x3d" + struct.pack(">I", 2) + s("bob") + s("123")
            if right:
                ways.pop(0)
            if ways:
                self.send(b"\x33" + s(ways[0]) + bytes([right]))
        self.send(b"\x34")

    def session(self):
        wrong = self.wrong
        while True:
            p = self.get()
            if p[0] == 90:
                self.send(b"\x5a" + s("x11") + struct.pack(">III", 7, 1000, 1000))       # it opens something here
                self.send(b"\x50" + s("keepalive@openssh.com") + b"\1")
                self.send(b"\x5b" + struct.pack(">IIII", 0, 5, 10, 4))                  # little room, small packets
            elif p[0] == 98 and s("exec") in p:
                self.send(b"\x63" + struct.pack(">I", 0))
                data = lambda b: self.send(b"\x5e" + struct.pack(">I", 0) + s(b))
                if wrong == "channel":
                    self.send(b"\x5e" + struct.pack(">I", 9) + s("x"))
                if wrong == "short":
                    self.send(b"\x5e" + struct.pack(">II", 0, 5000) + b"x")
                if wrong == "empty":
                    self.send(b"")
                if wrong == "gone":
                    return
                data(b"done\n")
            elif p[0] == 94:
                got = p[9:]
                self.seen.append(got)
                self.send(b"\x5d" + struct.pack(">II", 0, len(got)))
            elif p[0] == 96:
                self.send(b"\x62" + struct.pack(">I", 0) + s("exit-status") + b"\0" + struct.pack(">I", 0))
                self.send(b"\x61" + struct.pack(">I", 0))
            elif p[0] in (100, 82, 92):
                self.seen.append(p[0])
            elif p[0] in (97, 1):
                return


def answer(vm, question, typed, timeout=60):
    out = vm.wait(question, timeout)
    vm.type(typed + "\r")
    return out


def with_openssh(vm, folder):
    out = vm.run("ssh") + vm.run("ssh -x a@b") + vm.run("ssh 10.0.2.2") + vm.run("ssh a@b@c") + vm.run("ssh a@b:99999") + vm.run("ssh -p x a@b")
    check("ssh: mistakes in the line", all(t in out for t in ("use: ssh", "unknown option -x", "who are you", "no address: a@b@c", "no address: a@b:99999", "from 1 to 65535")), out)
    out = vm.run("ssh a@10.0.2.2:1 ls")
    check("ssh: nobody there", "No connection to 10.0.2.2, port 1" in out, out)

    # keys
    vm.send("ssh-keygen")
    out = answer(vm, "none: ", "") + vm.prompt()
    line = re.search(r"ssh-ed25519 \S+ planpi", out)[0]
    vm.send("ssh-keygen closed -C 'my key'")
    answer(vm, "none: ", "öpen me")
    out = answer(vm, "again: ", "öpen me") + vm.prompt()
    second = re.search(r"ssh-ed25519 \S+ my key", out)[0]
    out = vm.run("ssh-keygen") + vm.run("ssh-keygen ../x") + vm.run("ssh-keygen -l")
    check("ssh-keygen: no key is overwritten", "there is a key id_ed25519 already" in out and "the name can have" in out, out)
    check("ssh-keygen: the list", "no passphrase" in out and "with a passphrase" in out and line in out, out)
    out = vm.run("cat /home/ssh/keys/closed") + vm.run("ls /home/ssh/keys") + vm.run("write /home/ssh/known x") + vm.run("mv /home/ssh /home/x") + vm.run("cp /home/ssh/keys/closed /home/c") + vm.run("ls /home") + vm.run("cat /home/ssh/known")
    check("ssh: other programs can't reach the keys, or change the known servers", "PRIVATE" not in out and "id_ed25519" not in out and "folder  ssh/" in out and not re.search(r"\d  c\r|folder  x/", out) and "# The servers" in out, out)
    vm.admin("mkdir /limits/home")
    vm.put("spy.py", "import os\nfor f in '/home/ssh/known', '/home/ssh/keys/id_ed25519':\n    try: print(len(open(f).read()))\n    except OSError as e: print('no')\n")
    vm.admin("echo 'read: /home /lib' > /limits/home/spy.py")
    out = vm.run("spy.py")
    check("ssh: nor do limited ones that may read /home", re.search(r"\n\d+\r\nno\r", out), out)
    for name, passphrase, public in (("id_ed25519", "", line), ("closed", "öpen me", second)):
        text = vm.admin(f"cat /home/ssh/keys/{name}").replace("\r", "")
        path = f"{folder}/{name}"
        with open(path, "w") as f:
            f.write(text[text.index("-----BEGIN"):text.index("-----END")] + "-----END OPENSSH PRIVATE KEY-----\n")
        os.chmod(path, 0o600)
        r = subprocess.run(["ssh-keygen", "-y", "-P", passphrase, "-f", path], capture_output=True, text=True)
        check(f"ssh-keygen: OpenSSH reads the key {name}", r.stdout.split()[:2] == public.split()[:2], r)
    with open(f"{folder}/authorized", "w") as f:
        f.write(line + "\n")

    vm.admin("cp /limits/everyone /limits/before")
    vm.admin("grep -v ssh /limits/before > /limits/everyone")
    vm.send("ssh-keygen third")
    out = answer(vm, "none: ", "") + vm.prompt()
    vm.admin(re.search(r"sudo (echo .*everyone)", out)[1])
    vm.admin("rm /home/ssh/keys/third /home/ssh/keys/third.pub")
    check("ssh-keygen: says when the keys aren't hidden, and how to do it", "not allowed" in vm.run("cat /home/ssh/keys/closed") and "other programs can read" in out, out)

    # every kind of server
    servers = [(kind, bits, cipher, Real(folder, kind, f"Ciphers {cipher}", bits)) for kind, bits, cipher in (
        ("ed25519", None, "aes256-gcm@openssh.com"), ("rsa", 3072, "chacha20-poly1305@openssh.com"), ("ecdsa", 256, "aes128-gcm@openssh.com"),
        ("ecdsa", 384, "chacha20-poly1305@openssh.com"), ("ecdsa", 521, "aes256-gcm@openssh.com"))]
    try:
        for kind, bits, cipher, server in servers:
            vm.send(f"ssh {ME}@10.0.2.2:{server.port} 'echo out; echo err >&2; exit 0'")
            asked = answer(vm, "(yes/no) ", "yes")
            out = vm.prompt()
            check(f"ssh: a server with {kind} {bits or ''}, {cipher.split('@')[0]}", server.print in asked and re.search(r"\nout\r\n", out) and "err" in out, (asked, out, server.print))
            out = vm.run(f"ssh -p {server.port} {ME}@10.0.2.2 uname")
            lines = out.split("\r\n")
            check("ssh: which is known then; and it says that this is a test system", lines[1].startswith("Test system: ") and lines[2:3] == ["Linux"], out)
            out = vm.run(f"ssh -p {server.port} {ME}@10.0.2.2 uname | tr a-z A-Z")
            check("ssh: which isn't in what a pipe gets", "LINUX" in out and "TEST SYSTEM" not in out, out)
        port = servers[0][3].port
        there = f"ssh {ME}@10.0.2.2:{port}"

        # pipes
        big = os.urandom(3000)
        out = vm.run(f"cat /lib/sshlib.py | {there} md5sum")
        check("ssh: a pipe there", hashlib.md5(open("root/lib/sshlib.py", "rb").read()).hexdigest() in out, out)
        with open(f"{folder}/home/bytes", "wb") as f:
            f.write(big * 1000)
        t = time.time()
        vm.send(f"{there} cat bytes > /home/bytes")
        out = vm.wait("planpi:", 180) + vm.wait("> ")
        t = time.time() - t
        vm.put("sum.py", "import hashlib\nh = hashlib.sha256()\nf = open('/home/bytes', 'rb')\nwhile b := f.read(100000): h.update(b)\nprint(h.hexdigest())\n")
        out += vm.run("sum.py")
        check(f"ssh: 3 MB from there ({3 / t:.1f} MB/s)", hashlib.sha256(big * 1000).hexdigest() in out, out)
        vm.send(f"cat /home/bytes | {there} 'cat > back; cmp back bytes && echo same'")
        check("ssh: and back", "\nsame" in vm.wait("planpi:", 180) + vm.wait("> "))
        vm.run("rm /home/bytes")
        vm.put("status.py", f"import subprocess, sys\nr = subprocess.run(['ssh', '{ME}@10.0.2.2:{port}', 'exit 7'])\nprint('status', r.returncode)\n")
        out = vm.run("status.py")
        check("ssh: the status of the command", "status 7" in out, out)
        renews = Real(folder, "ed25519", "RekeyLimit 200K")
        servers.append((0, 0, 0, renews))
        vm.send(f"ssh {ME}@10.0.2.2:{renews.port} 'cat | cat bytes - | md5sum'" + " < /lib/sshlib.py")
        answer(vm, "(yes/no) ", "yes")
        vm.wait("planpi:", 60), vm.wait("> ")
        vm.send(f"cat /lib/sshlib.py | ssh {ME}@10.0.2.2:{renews.port} 'head -c 2000000 bytes; cat' > /home/bytes")
        vm.wait("planpi:", 120), vm.wait("> ")
        out = vm.run("sum.py")
        renews.log.flush()
        check("ssh: new keys on the way", hashlib.sha256((big * 1000)[:2000000] + open("root/lib/sshlib.py", "rb").read()).hexdigest() in out, out)
        vm.run("rm /home/bytes")

        # a key with a passphrase
        with open(f"{folder}/authorized", "w") as f:
            f.write(second + "\n")
        vm.send(f"{there} echo in")
        answer(vm, "key closed: ", "wrong")
        out = answer(vm, "key closed: ", "öpen me") + vm.prompt()
        check("ssh: a key with a passphrase", "\nin\r" in out and "isn't the passphrase" in out, out)
        for n, cipher in enumerate(("aes256-ctr", "aes128-ctr")):
            path = f"{folder}/linux{n}"
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "from Linux", "-Z", cipher, "-f", path], check=True)
            vm.put(f"/home/linux{n}", open(path).read())
            vm.admin(f"mv /home/linux{n} /home/ssh/keys/linux{n}")
            with open(f"{folder}/authorized", "w") as f:
                f.write(open(path + ".pub").read())
            vm.send(f"ssh -i linux{n} {ME}@10.0.2.2:{port} echo in")
            out = answer(vm, f"key linux{n}: ", "from Linux") + vm.prompt()
            check(f"ssh: a key from Linux, {cipher}", "\nin\r" in out, out)
            vm.admin(f"rm /home/ssh/keys/linux{n}")
        out = vm.run(f"ssh -i id_ed25519 {ME}@10.0.2.2:{port} echo in")
        check("ssh: a key that isn't wanted there", "doesn't let" in out, out)
        with open(f"{folder}/authorized", "w") as f:
            f.write(line + "\n")
        on_the_text_screen(vm, port)
        in_a_window(vm, port, folder)
    finally:
        for *_, server in servers:
            server.close()


def on_the_text_screen(vm, port):
    vm.send(f"ssh {ME}@10.0.2.2:{port}")
    time.sleep(2)
    vm.type("printf '\\033[31mred\\033[0m\\033[10;5Hthere'; stty size\r")
    time.sleep(1)
    row = vm.screen()[10]
    text = "".join(c for c, _ in row)
    check("ssh: the text screen", text.startswith("    there24 80") or text.startswith("    there25 80"), text)
    check("ssh: with colors", any(a & 15 == 4 and c == "r" for r in vm.screen() for c, a in r))
    vm.type("sleep 100\r")
    time.sleep(0.5)
    vm.type("\x03")
    time.sleep(0.5)
    vm.type("clear; echo still here\r")
    time.sleep(1)
    check("ssh: Ctrl-C is for the program there", any("still here" in vm.text(y) for y in range(1, 5)), [vm.text(y) for y in range(8)])
    vm.type("exit\r")
    out = vm.prompt()
    check("ssh: exit", "still" in vm.run("echo still") and "ssh" not in vm.run("ps"), out)


def in_a_window(vm, port, folder):
    from desktop import Mouse
    vm.run("desktop")
    time.sleep(2)
    m = Mouse(vm)
    name = f"ssh {ME}@10.0.2.2:{port}"
    vm.run("/apps/term9.py /home &")
    time.sleep(2)
    inside = f"'/windows/{name}/text/contents'"

    def until(title, pattern, line="cat " + inside, tries=40):
        for _ in range(tries):
            out = vm.admin(line).replace("\r", "")
            if re.search(pattern, out, re.S):
                break
            time.sleep(0.3)
        check("ssh: " + title, re.search(pattern, out, re.S), out)
        return out

    def type(text):
        vm.keys(*(USUAL.get(c, c) for c in text))
    vm.run(f"write /windows/term9/do ssh {ME}@10.0.2.2:{port} ls home; uname")
    until("a command in term9", r"% ssh.*Linux\n/home% ", "cat /windows/term9/text.txt")
    vm.run(f"write /windows/term9/do ssh {ME}@10.0.2.2:{port}")
    until("a login from term9 opens a window", r"\n\$\n")
    out = vm.run("cat " + inside) + vm.run(f"write '/windows/{name}/events' key 97") + vm.run(f"rm -r '/windows/{name}'") + vm.run(f"write {inside} x") + vm.run(f"cat '/windows/{name}/contents'")
    check("ssh: other programs can't look into it, or type there", "$" not in out and "\r\nx" not in out, out)
    place = until("where it is", r"x: \d+", f"cat '/windows/{name}/contents'")
    x, y = (int(re.search(rf"\n{k}: (\d+)", place)[1]) for k in "xy")
    m.click(x + 200, y + 300)
    type("stty size; ls --color=always -d /usr\n")
    text = until("keys, the size, colors", r"inks: [^\n]*#72a3ff.*\n24 80\n.*/usr")
    if os.environ.get("SHOTS"):
        m.command(f"screendump {os.environ['SHOTS']}/ssh.ppm")
        time.sleep(1)
    m.command("sendkey meta_l-up")
    time.sleep(1)
    type("clear; stty size\n")
    until("another size", r"\n(4[0-9] 12[0-9])\n")
    m.command("sendkey meta_l-down")
    time.sleep(0.5)
    type("clear; seq 200\n")
    until("what has gone", r"scroll: (\d{3}) 24 \d+.*\n200\n")
    m.command("sendkey shift-pgup")
    until("can be looked at", r"\n160\n")
    type("clear\n")
    type("echo copy-this\n")
    until("typing goes back to the end", r"\ncopy-this\n")
    out = vm.admin("cat " + inside).replace("\r", "").split("\n\n", 1)[1].split("\n")
    row = out.index("copy-this")
    m.drag((x + 1 + 4 + 1, y + 24 + 4 + row * 16 + 8), (x + 1 + 4 + 9 * 8 + 1, y + 24 + 4 + row * 16 + 8))
    vm.keys("ctrl-shift-c")
    time.sleep(0.5)
    out = vm.run("cat /clipboard")
    check("ssh: copy", "copy-this" in out, out)
    vm.run("write /clipboard echo pasted | tr a-z A-Z")
    m.click(x + 300, y + 200)
    vm.keys("ctrl-shift-v", "ret")
    until("paste", r"\nPASTED\n")
    if shutil.which("vim"):
        shutil.copy("tests/smoke.py", f"{folder}/home/some.py")
        type("vim some.py\n")
        until("vim", r"\nimport math, os.*some.py.*Top")
        type("ggdd:wq\n")
        until("vim is left again, and what was there is back", r"\nPASTED\n.*\$ vim some.py\n")
        check("ssh: vim has saved", open(f"{folder}/home/some.py").read() == open("tests/smoke.py").read().split("\n", 1)[1])
    type("exit\n")
    until("the window goes with the login", r"^(?!.*ssh)", "ls /windows")
    # the X, and the program in the menu
    vm.run("/apps/SSH.py &")
    until("the program in the menu asks", r"SSH/", "ls /windows")
    vm.put("try.py", f"from window import change\nimport planpi\nchange('/windows/SSH/target', '{ME}@10.0.2.2:{port}')\nplanpi.append('/windows/SSH/events', 'click ok\\n')\n")
    vm.run("try.py")
    until("and logs in", r"\n\$\n")
    vm.admin(f"write '/windows/{name}/events' close")
    until("X ends it", r"^(?!.*ssh)", "ps")


def with_a_fake(vm):
    f = Fake()
    vm.send(f"ssh bob@10.0.2.2:{f.port} ls")
    answer(vm, "(yes/no) ", "yes")
    out = answer(vm, "Password of bob at [10.0.2.2]:%d: " % f.port, "wrong")
    out += answer(vm, "Password of bob at ", "pass Ωord") + vm.prompt()
    check("ssh: a password", "\ndone\r" in out and "wasn't right" in out and "wrong" in f.seen and "Ωord" not in out, (out, f.seen[1:]))
    check("ssh: no codes from the server's greeting", "Hello ]0;evil[2J from the fake" in out, out)
    check("ssh: the server may open nothing here", 92 in f.seen and 82 in f.seen, f.seen[1:])
    f.close()
    f = Fake(ways="keyboard-interactive+password")
    vm.send(f"echo 0123456789abcdef | ssh bob@10.0.2.2:{f.port} cat")
    answer(vm, "(yes/no) ", "yes")
    out = answer(vm, "Name: ", "bob") + answer(vm, "Code: ", "123") + answer(vm, "Password of bob", "pass Ωord") + vm.prompt()
    sent = [b for b in f.seen if isinstance(b, bytes) and len(b) <= 4]
    check("ssh: questions, and then a password; a pipe in small pieces", "\ndone\r" in out and b"".join(sent) == b"0123456789abcdef\n" and "123" not in out.split("Code")[-1], (out, sent))
    port = f.port
    f.close()
    f.sock = socket.create_server(("127.0.0.1", port))         # another server at the same place
    f.key = ed25519.Ed25519PrivateKey.generate()
    threading.Thread(target=f.serve, daemon=True).start()
    out = vm.run(f"ssh bob@10.0.2.2:{port} ls")
    check("ssh: another key than before", "is another one than before" in out and "Password" not in out, out)
    out = vm.run(f"ssh -R 10.0.2.2:{port}") + vm.run(f"ssh -R 10.0.2.2:{port}")
    check("ssh: which can be forgotten", "is forgotten" in out and "isn't known" in out, out)
    f.close()
    for wrong, why in (("signature", "can't prove"), ("zero", "isn't right"), ("cut", "too short"), ("length", "a packet's size"), ("not ssh", "not an SSH server"), ("old", "old version"),
                       ("ciphers", "no encryption in common"), ("ignore", "unexpected"), ("ignore first", "doesn't belong")):
        f = Fake(wrong)
        out = vm.run(f"ssh bob@10.0.2.2:{f.port} ls")
        check(f"ssh: a server that lies: {wrong}", why in out and "Traceback" not in out and "yes/no" not in out, out)
        f.close()
    for wrong, why in (("tamper", "changed on the way"), ("channel", "isn't there"), ("short", "too short"), ("empty", "empty packet"), ("gone", "closed the connection")):
        f = Fake(wrong)
        vm.send(f"ssh bob@10.0.2.2:{f.port} ls > /home/out")
        out = answer(vm, "(yes/no) ", "yes")
        if wrong != "tamper":
            out += answer(vm, "Password of bob", "pass Ωord")
        out += vm.prompt()
        check(f"ssh: a server that lies: {wrong}", (why in out or wrong == "gone" and "Connection reset by peer" in out) and "Traceback" not in out, out)
        f.close()


def ssh(kernel):
    if not SSHD:
        print("      there is no sshd here: ssh isn't tested")
        return
    with tempfile.TemporaryDirectory() as folder:
        os.mkdir(folder + "/home")
        with open(folder + "/run", "w") as f:       # whatever the login shell is, it sees nothing of the real home
            f.write(f"#!/bin/bash\nexport HOME={folder}/home HISTFILE= PS1='$ '\ncd $HOME\n"
                    "if [ -n \"$SSH_ORIGINAL_COMMAND\" ]; then exec /bin/bash --norc --noprofile -c \"$SSH_ORIGINAL_COMMAND\"; fi\nexec /bin/bash --norc --noprofile\n")
        os.chmod(folder + "/run", 0o755)
        vm = VM(kernel, "128M", usual=True, extra=["-nic", "user,model=e1000"])
        try:
            time.sleep(3)                           # until there is an address
            with_a_fake(vm)
            with_openssh(vm, folder)
        finally:
            vm.close()


if __name__ == "__main__":
    ssh(sys.argv[1])
