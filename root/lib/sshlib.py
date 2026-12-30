"""SSH, the protocol (RFC 4251 to 4254), as a client: /bin/ssh.py uses it.

Only what is considered safe today: keys agreed on with Curve25519, packets with AES-GCM or ChaCha20-Poly1305,
servers with Ed25519, ECDSA or RSA keys, and Ed25519 keys for the user. The cryptography is in C (_ssh)."""
import os
import re
import socket
import time
from binascii import a2b_base64, b2a_base64
from hashlib import sha256

import _ssh

FOLDER = "/home/ssh"
KNOWN, KEYS = FOLDER + "/known", FOLDER + "/keys"
VERSION = b"SSH-2.0-planpi"
KEX = ["curve25519-sha256", "curve25519-sha256@libssh.org"]
HOST_KEYS = {"ssh-ed25519": ["ssh-ed25519"], "ecdsa-sha2-nistp256": ["ecdsa-sha2-nistp256"], "ecdsa-sha2-nistp384": ["ecdsa-sha2-nistp384"],
             "ecdsa-sha2-nistp521": ["ecdsa-sha2-nistp521"], "ssh-rsa": ["rsa-sha2-512", "rsa-sha2-256"]}     # kind of key: its signatures
CIPHERS = ["aes256-gcm@openssh.com", "chacha20-poly1305@openssh.com", "aes128-gcm@openssh.com"]
MACS = ["hmac-sha2-256", "hmac-sha2-512"]       # these ciphers need none, but the lists can't be empty
DISCONNECT, IGNORE, UNIMPLEMENTED, DEBUG, SERVICE_REQUEST, SERVICE_ACCEPT, EXT_INFO = 1, 2, 3, 4, 5, 6, 7
KEXINIT, NEWKEYS, ECDH_INIT, ECDH_REPLY = 20, 21, 30, 31
AUTH_REQUEST, AUTH_FAILURE, AUTH_SUCCESS, AUTH_BANNER, AUTH_60, AUTH_ANSWER = 50, 51, 52, 53, 60, 61
GLOBAL_REQUEST, REQUEST_SUCCESS, REQUEST_FAILURE = 80, 81, 82
OPEN, OPENED, NOT_OPENED, ADJUST, DATA, MORE_DATA, EOF, CLOSE, REQUEST, SUCCESS, FAILURE = 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100
WINDOW, PIECE = 1 << 20, 32768                  # how much may be on the way to us; at most so much in a packet
RENEW = 1 << 30                                 # new keys after so many bytes


class SSHError(Exception):
    """The text is for the user."""


# ---- how values are written ----
def number(n):
    return n.to_bytes(4, "big")


def string(s):
    s = s.encode() if isinstance(s, str) else bytes(s)
    return number(len(s)) + s


def mpint(data):
    """A positive number, given as bytes."""
    data = data.lstrip(b"\0")
    return string(b"\0" + data if data and data[0] & 128 else data)


class Reader:
    """Takes values out of a packet. Whatever is wrong with it is an SSHError."""

    def __init__(self, data, at=0):
        self.data, self.at = data, at

    def bytes(self, n):
        if n > len(self.data) - self.at:
            raise SSHError("The server sent something that isn't right (too short)")
        self.at += n
        return self.data[self.at - n:self.at]

    def byte(self):
        return self.bytes(1)[0]

    def number(self):
        return int.from_bytes(self.bytes(4), "big")

    def string(self):
        return self.bytes(self.number())

    def text(self):
        return self.string().decode("utf-8", "replace")

    def names(self):
        text = self.text()
        return text.split(",") if text else []

    def rest(self):
        return self.data[self.at:]


def clean(text, lines=True):
    """A text of the server without codes that could do something on the screen."""
    return "".join(c for c in text.replace("\r\n", "\n") if c >= " " and not "\x7f" <= c < "\xa0" or c == "\n" and lines or c == "\t")


def fingerprint(blob):
    return "SHA256:" + b2a_base64(sha256(blob).digest()).decode().strip().rstrip("=")


# ---- the keys of servers ----
def _der(kind, data):
    size = len(data)
    head = bytes([size]) if size < 128 else bytes([0x82, size >> 8, size & 255])
    return bytes([kind]) + head + data


def check_signature(blob, message, signature, allowed):
    """Whether the owner of the key blob made it."""
    r, s = Reader(blob), Reader(signature)
    kind, how, made = r.text(), s.text(), s.string()
    if how != allowed or how not in HOST_KEYS.get(kind, ()):
        return False
    if kind == "ssh-ed25519":
        return _ssh.verify("ed25519", r.string(), message, made)
    if kind == "ssh-rsa":
        e, n = r.string(), r.string()
        size = len(n.lstrip(b"\0"))
        if not 256 <= size <= 1024 or len(e) > 8 or len(made) > size:
            return False
        return _ssh.verify("rsa512" if how.endswith("512") else "rsa256", _der(0x30, _der(2, n) + _der(2, e)), message, b"\0" * (size - len(made)) + made)
    name, point, numbers = r.text(), r.string(), Reader(made)
    size = {"nistp256": 32, "nistp384": 48, "nistp521": 66}[kind.rpartition("-")[2]]
    a, b = numbers.string().lstrip(b"\0"), numbers.string().lstrip(b"\0")
    if name != kind.rpartition("-")[2] or len(a) > size or len(b) > size:
        return False
    return _ssh.verify("p" + name[5:], point, message, b"\0" * (size - len(a)) + a + b"\0" * (size - len(b)) + b)


def host_name(host, port):
    return host.lower() if port == 22 else f"[{host.lower()}]:{port}"


def known_keys(name):
    """{kind: blob} of a server that has been seen."""
    found = {}
    try:
        with open(KNOWN) as f:
            for line in f:
                words = line.split()
                if len(words) >= 3 and not line.startswith(("#", "@")) and name in words[0].split(","):
                    try:
                        found[words[1]] = a2b_base64(words[2])
                    except ValueError:
                        pass
    except OSError:
        pass
    return found


def remember_key(name, blob):
    kind = Reader(blob).text()
    if not os.path.isdir(FOLDER):
        os.mkdir(FOLDER)
    with open(KNOWN, "a") as f:
        f.write(f"{name} {kind} {b2a_base64(blob).decode().strip()}\n")


def forget_keys(name):
    """Returns how many there were."""
    try:
        with open(KNOWN) as f:
            lines = f.read().split("\n")
    except OSError:
        return 0
    left = [line for line in lines if line.startswith("#") or name not in (line.split() or [""])[0].split(",")]
    if len(left) != len(lines):
        with open(KNOWN, "w") as f:
            f.write("\n".join(left))
    return len(lines) - len(left)


# ---- the user's keys, in OpenSSH's files ----
NOT_HIDDEN = f"""Warning: other programs can read your keys. This hides them:
    sudo echo "hide: {KEYS}" >> /limits/everyone
"""


def hidden():
    """Whether other programs can't read the keys. A /limits/everyone that the user has changed may lack the line."""
    try:
        with open("/limits/everyone") as f:
            return any(line.startswith("hide:") and (KEYS in line.split() or FOLDER in line.split()) for line in f)
    except OSError:
        return False


MAGIC = b"openssh-key-v1\0"
BEGIN, END = "-----BEGIN OPENSSH PRIVATE KEY-----", "-----END OPENSSH PRIVATE KEY-----"


class KeyFile:
    """A private key. blob is its public half; secret is None while a passphrase is missing."""

    def __init__(self, text):
        text = text.replace("\r", "")
        if BEGIN not in text or END not in text:
            raise SSHError("this isn't a private key of OpenSSH")
        try:
            data = a2b_base64(text.split(BEGIN)[1].split(END)[0].replace("\n", ""))
        except ValueError:
            raise SSHError("the file is damaged") from None
        if not data.startswith(MAGIC):
            raise SSHError("the file is damaged")
        r = Reader(data, len(MAGIC))
        self.cipher, self.kdf, options, count = r.text(), r.text(), r.string(), r.number()
        self.blob, self.closed = r.string(), r.string()
        if count != 1 or Reader(self.blob).text() != "ssh-ed25519":
            raise SSHError("only keys of the kind ed25519 can be used")
        self.secret, self.comment = None, ""
        if self.kdf == "bcrypt" and self.cipher in ("aes256-ctr", "aes128-ctr"):
            options = Reader(options)
            self.salt, self.rounds = options.string(), options.number()
            if not 0 < len(self.salt) <= 256 or not 0 < self.rounds <= 2000:
                raise SSHError("the file is damaged")
        elif self.kdf == "none" and self.cipher == "none":
            if not self._read(self.closed):
                raise SSHError("the file is damaged")
        else:
            raise SSHError(f"the encryption {clean(self.cipher)} isn't known here")

    def _read(self, data):
        r = Reader(data)
        if r.number() != r.number():
            return False                        # the wrong passphrase
        if r.text() != "ssh-ed25519" or r.string() != Reader(self.blob, 15).string():
            raise SSHError("the file is damaged")
        self.secret, self.comment = r.string(), clean(r.text(), False)
        if len(self.secret) != 64:
            raise SSHError("the file is damaged")
        return True

    def open(self, passphrase):
        """Whether the passphrase is right."""
        size = 32 if self.cipher == "aes256-ctr" else 16
        if not passphrase:
            return False
        key = _ssh.bcrypt_pbkdf(passphrase.encode(), self.salt, self.rounds, size + 16)
        try:
            return self._read(_ssh.aes_ctr(key[:size], key[size:], self.closed))
        except SSHError:
            return False


def make_key(passphrase="", comment="", secret=None, rounds=24):
    """A new key: the texts of the private and the public file."""
    secret = secret or _ssh.new_key()
    blob = string("ssh-ed25519") + string(secret[32:])
    check = os.urandom(4)
    inside = check + check + blob + string(secret) + string(comment)
    inside += bytes(range(1, 1 + -len(inside) % 16))
    options, names = b"", ("none", "none")
    if passphrase:
        salt = os.urandom(16)
        key = _ssh.bcrypt_pbkdf(passphrase.encode(), salt, rounds, 48)
        inside, options, names = _ssh.aes_ctr(key[:32], key[32:], inside), string(salt) + number(rounds), ("aes256-ctr", "bcrypt")
    data = MAGIC + string(names[0]) + string(names[1]) + string(options) + number(1) + string(blob) + string(inside)
    text = b2a_base64(data).decode().replace("\n", "")
    lines = [text[i:i + 70] for i in range(0, len(text), 70)]
    return "\n".join([BEGIN] + lines + [END, ""]), f"ssh-ed25519 {b2a_base64(blob).decode().strip()} {comment}\n"


# ---- the connection ----
class Transport:
    """Packets to and from the server.

    wait(sock, writing) waits until the socket is ready; it may raise to give up. check_host(blob) says whether this is the
    server; it may ask the user, and gets the key's bytes."""

    def __init__(self, sock, host, port, wait, check_host):
        self.sock, self.name, self.wait, self.check_host = sock, host_name(host, port), wait, check_host
        sock.setblocking(False)
        self.data, self.at = bytearray(), 0     # what has come, and how much of it is done
        self.out = []                           # packets that wait until new keys are agreed on
        self.sealer = self.opener = None
        self.sent_count = self.got_count = 0    # numbers of packets
        self.bytes = 0                          # with these keys
        self.session = None
        self.strict = False
        self.kex = None                         # our list of what we can do, while keys are agreed on
        self.server = ""
        self.banner = None
        self.ended = False

    # bytes
    def _more(self, block=True):
        """Gets more from the server. False: nothing now."""
        while True:
            try:
                new = self.sock.recv(65536)
            except BlockingIOError:
                if not block:
                    return False
                self.wait(self.sock, False)
                continue
            except OSError as e:
                raise SSHError(f"The connection is lost: {e.strerror or e}") from None
            if not new:
                self.ended = True
                raise SSHError("The server has closed the connection")
            if self.at:
                self.data = self.data[self.at:]
                self.at = 0
            self.data += new
            return True

    def _write(self, data):
        data = memoryview(data)
        while data:
            try:
                n = self.sock.send(data)
            except BlockingIOError:
                n = 0
            except OSError as e:
                raise SSHError(f"The connection is lost: {e.strerror or e}") from None
            data = data[n:]
            if data and not n:
                self.wait(self.sock, True)

    # packets
    def _send(self, payload, steps=16):
        if self.sealer:
            packet = self.sealer.seal(self.sent_count, payload, steps)
        else:
            padding = 8 - (5 + len(payload)) % 8
            padding += 8 * (padding < 4)
            packet = number(1 + len(payload) + padding) + bytes([padding]) + payload + os.urandom(padding)
        self.sent_count = self.sent_count + 1 & 0xffffffff
        self.bytes += len(packet)
        self._write(packet)

    def send(self, payload, steps=16):
        if self.kex and payload[0] >= SERVICE_REQUEST:
            self.out.append((payload, steps))
            return
        self._send(payload, steps)
        if self.bytes > RENEW and self.session and not self.kex:
            self.start_kex()

    def _packet(self, block):
        """The next one, or None if there is none yet."""
        while True:
            have = len(self.data) - self.at
            if have >= 4:
                start = bytes(self.data[self.at:self.at + 4])
                if self.opener:
                    size = self.opener.size(self.got_count, start)
                else:
                    size = int.from_bytes(start, "big") + 4
                    if size % 8 or not 16 <= size <= 40000:
                        size = 0
                if not size:
                    raise SSHError("The server sent something that isn't right (a packet's size)")
                if have >= size:
                    break
            if not self._more(block):
                return None
        packet = bytes(self.data[self.at:self.at + size])
        self.at += size
        if self.opener:
            payload = self.opener.open(self.got_count, packet)
            if payload is None:
                raise SSHError("A packet isn't the server's: it was changed on the way")
        else:
            if not 4 <= packet[4] <= size - 6:
                raise SSHError("The server sent something that isn't right (padding)")
            payload = packet[5:size - packet[4]]
        self.got_count = self.got_count + 1 & 0xffffffff
        self.bytes += size
        if not payload:
            raise SSHError("The server sent an empty packet")
        return payload

    def receive(self, block=True):
        """The next packet that is for the caller; None (only without block): not now."""
        while True:
            p = self._packet(block)
            if p is None:
                return None
            kind = p[0]
            if self.strict and not self.session and kind not in (KEXINIT, ECDH_REPLY, NEWKEYS, DISCONNECT):
                raise SSHError("The server sent a packet that doesn't belong there")
            if kind == DISCONNECT:
                r = Reader(p, 5)
                self.ended = True
                raise SSHError("The server has ended the connection: " + clean(r.text(), False)[:300])
            if kind == KEXINIT:
                self._kex(p)
            elif kind in (IGNORE, DEBUG, UNIMPLEMENTED, EXT_INFO):
                pass
            elif kind == GLOBAL_REQUEST:
                r = Reader(p, 1)
                r.string()
                if r.byte():
                    self.send(bytes([REQUEST_FAILURE]))
            elif kind < 50 and kind != SERVICE_ACCEPT:
                raise SSHError(f"The server sent something unexpected ({kind})")
            else:
                if not self.session:
                    raise SSHError("The server sent something before there were keys")
                return p
            if self.bytes > RENEW and self.session and not self.kex:
                self.start_kex()

    # the beginning
    def start(self):
        self._write(VERSION + b"\r\n")
        for _ in range(50):
            while b"\n" not in self.data:
                if len(self.data) > 8192:
                    raise SSHError("This is not an SSH server")
                self._more()
            line, _, rest = bytes(self.data).partition(b"\n")
            self.data = bytearray(rest)
            if line.startswith(b"SSH-"):
                self.server = line.rstrip(b"\r")
                break
        else:
            raise SSHError("This is not an SSH server")
        if not self.server.startswith((b"SSH-2.0-", b"SSH-1.99-")):
            raise SSHError("The server only speaks an old version of SSH, which isn't safe")
        self.start_kex()
        while not self.session or self.kex:
            p = self._packet(True)
            if p[0] == DISCONNECT:
                raise SSHError("The server has ended the connection: " + clean(Reader(p, 5).text(), False)[:300])
            if p[0] == KEXINIT:
                self._kex(p)
            elif p[0] not in (IGNORE, DEBUG, UNIMPLEMENTED):
                raise SSHError("The server sent something unexpected")

    def start_kex(self):
        known = known_keys(self.name)           # the kinds that can be compared come first
        keys = sum((HOST_KEYS[k] for k in sorted(HOST_KEYS, key=lambda k: (k not in known, list(HOST_KEYS).index(k)))), [])
        extra = [] if self.session else ["ext-info-c", "kex-strict-c-v00@openssh.com"]
        lists = [KEX + extra, keys, CIPHERS, CIPHERS, MACS, MACS, ["none"], ["none"], [], []]
        self.kex = bytes([KEXINIT]) + os.urandom(16) + b"".join(string(",".join(names)) for names in lists) + b"\0" + number(0)
        self.offered = keys
        self._send(self.kex)

    def _kex(self, theirs):
        """The server's KEXINIT has come: agree on new keys."""
        if not self.kex:
            self.start_kex()
        r = Reader(theirs, 17)
        lists = [r.names() for _ in range(10)]
        guessed = r.byte()

        def choose(ours, names, what):
            for name in ours:
                if name in names:
                    return name
            raise SSHError(f"The server and Plan Π have no {what} in common. It offers: " + clean(", ".join(names), False)[:400])
        if not self.session and "kex-strict-s-v00@openssh.com" in lists[0]:
            self.strict = True
            if self.got_count != 1:
                raise SSHError("The server sent a packet that doesn't belong there")
        kex, host = choose(KEX, lists[0], "way to agree on keys"), choose(self.offered, lists[1], "kind of host key")
        sealer, opener = choose(CIPHERS, lists[2], "encryption"), choose(CIPHERS, lists[3], "encryption")
        if "none" not in lists[6] or "none" not in lists[7]:
            raise SSHError("The server wants compression")
        skip = guessed and (lists[0][:1] != [kex] or lists[1][:1] != [host])
        secret = os.urandom(32)
        public = _ssh.x25519(secret)
        self._send(bytes([ECDH_INIT]) + string(public))

        def next_of(kind):
            while True:
                p = self._packet(True)
                if p[0] == kind:
                    return p
                if p[0] == DISCONNECT:
                    raise SSHError("The server has ended the connection: " + clean(Reader(p, 5).text(), False)[:300])
                if p[0] not in (IGNORE, DEBUG, UNIMPLEMENTED) or self.strict and not self.session:
                    raise SSHError(f"The server sent something unexpected ({p[0]})")
        if skip:
            self._packet(True)
        r = Reader(next_of(ECDH_REPLY), 1)
        blob, point, signature = r.string(), r.string(), r.string()
        if len(point) != 32:
            raise SSHError("The server's half of the key isn't right")
        shared = _ssh.x25519(secret, point)
        if shared == bytes(32):
            raise SSHError("The server's half of the key isn't right")
        shared = mpint(shared)
        digest = sha256(string(VERSION) + string(self.server) + string(self.kex) + string(theirs) + string(blob) + string(public) + string(point) + shared).digest()
        if not check_signature(blob, digest, signature, host):
            raise SSHError("The server can't prove that the key is its own")
        if self.session is None or blob != self.host_key:
            if self.session is not None:
                raise SSHError("The server has another key than at the beginning")
            if not self.check_host(blob):
                raise SSHError("Not connected")
            self.host_key = blob
        session = self.session or digest

        def key(letter, size):
            out = sha256(shared + digest + letter + session).digest()
            while len(out) < size:
                out += sha256(shared + digest + out).digest()
            return out[:size]
        sizes = {"aes256-gcm@openssh.com": 32, "aes128-gcm@openssh.com": 16}
        self._send(bytes([NEWKEYS]))
        self.sealer = _ssh.Cipher(sealer, key(b"C", sizes.get(sealer, 64)), key(b"A", 12))
        if self.strict:
            self.sent_count = 0
        if next_of(NEWKEYS) != bytes([NEWKEYS]):
            raise SSHError("The server sent something that isn't right")
        self.opener = _ssh.Cipher(opener, key(b"D", sizes.get(opener, 64)), key(b"B", 12))
        if self.strict:
            self.got_count = 0
        self.session, self.kex, self.bytes, self.cipher = session, None, 0, sealer
        waiting, self.out = self.out, []
        for payload, steps in waiting:
            self.send(payload, steps)

    def close(self):
        try:
            if not self.ended:
                self.sock.send(b"") if self.sealer is None else self._send(bytes([DISCONNECT]) + number(11) + string("") + string(""))
        except (SSHError, OSError):
            pass
        self.sock.close()


def connect(host, port, wait, check_host, timeout=30):
    sock = None
    try:
        sock = socket.create_connection((host, port), timeout)
    except socket.gaierror:
        raise SSHError(f"There is no address for {host}") from None
    except TimeoutError:
        raise SSHError(f"{host} doesn't answer") from None
    except OSError as e:
        raise SSHError(f"No connection to {host}, port {port}: {e.strerror or e}") from None
    t = Transport(sock, host, port, wait, check_host)
    try:
        t.start()
    except BaseException:
        sock.close()
        raise
    return t


# ---- who the user is ----
def log_in(t, user, keys, ask, tell):
    """keys: [(name, KeyFile)]. ask(prompt, shown) asks the user, and returns None to give up; tell(text) shows something."""
    t.send(bytes([SERVICE_REQUEST]) + string("ssh-userauth"))

    def answer():
        while True:
            p = t.receive()
            if p[0] != AUTH_BANNER:
                return p
            tell(clean(Reader(p, 1).text())[:4000])

    def request(method, rest=b""):
        t.send(start + string(method) + rest, 128)

    def failed(p):
        """Whether it wasn't right. Then ways is what else can be tried; partly: it was, but something more is needed."""
        nonlocal ways, partly
        if p[0] == AUTH_SUCCESS:
            return False
        if p[0] != AUTH_FAILURE:
            raise SSHError(f"The server sent something unexpected ({p[0]})")
        r = Reader(p, 1)
        ways, partly = r.names(), bool(r.byte())
        return True
    if t.receive()[0] != SERVICE_ACCEPT:
        raise SSHError("The server sent something unexpected")
    start = bytes([AUTH_REQUEST]) + string(user) + string("ssh-connection")
    ways, partly = [], False
    request("none")
    if not failed(answer()):
        return
    tried, asked = set(), 0
    while True:
        before = list(ways)
        if "publickey" in ways:
            for name, key in keys:
                if name in tried or "publickey" not in ways:
                    continue
                tried.add(name)
                public = string("ssh-ed25519") + string(key.blob)
                request("publickey", b"\0" + public)
                p = answer()
                if p[0] != AUTH_60:
                    if not failed(p):
                        return
                    continue
                for _ in range(3):
                    if key.secret:
                        break
                    typed = ask(f"Passphrase of the key {name}: ", False)
                    if not typed:
                        break                   # without this key, then
                    if not key.open(typed):
                        tell("That isn't the passphrase.\n")
                if not key.secret:
                    continue
                signed = start + string("publickey") + b"\1" + public
                request("publickey", b"\1" + public + string(string("ssh-ed25519") + string(_ssh.sign(key.secret, string(t.session) + signed))))
                if not failed(answer()):
                    return
                if partly:
                    break
        if partly and ways != before:
            partly = False
            continue
        way = next((w for w in ("keyboard-interactive", "password") if w in ways and (w, 3) not in tried), None)
        if not way:
            raise SSHError(f"The server doesn't let {user} in" + ("" if asked else ". It wants: " + clean(", ".join(ways), False)[:200]))
        if asked and not partly:
            tell("That wasn't right.\n")
        asked += 1
        partly = False
        for n in 1, 2, 3:
            if (way, n) not in tried:
                tried.add((way, n))
                break
        if way == "password":
            typed = ask(f"Password of {user} at {t.name}: ", False)
            if typed is None:
                raise SSHError("Not logged in")
            request("password", b"\0" + string(typed))
            p = answer()
            if p[0] == AUTH_60:
                raise SSHError("The server wants another password first; that isn't possible from here")
        else:
            request("keyboard-interactive", string("") + string(""))
            p = answer()
            while p[0] == AUTH_60:
                r = Reader(p, 1)
                title, text, _, count = clean(r.text(), False), clean(r.text()), r.string(), r.number()
                if title or text:
                    tell("\n".join(s for s in (title, text) if s)[:2000] + "\n")
                if count > 20:
                    raise SSHError("The server asks too much")
                answers = []
                for _ in range(count):
                    prompt, shown = clean(r.text(), False)[:200], bool(r.byte())
                    typed = ask(f"({user} at {t.name}) {prompt}", shown)
                    if typed is None:
                        raise SSHError("Not logged in")
                    answers.append(typed)
                t.send(bytes([AUTH_ANSWER]) + number(count) + b"".join(string(a) for a in answers), 128)
                p = answer()
        if not failed(p):
            return


class Channel:
    """What runs on the server: a shell, or a command. on_data(bytes, error) gets what it shows."""

    def __init__(self, t, on_data):
        self.t, self.on_data = t, on_data
        self.status = self.signal = None
        self.closed = self.done = self.sent_end = False
        self.waiting = bytearray()              # to be sent when the server has room
        self.end_after = False
        self.taken = 0
        t.send(bytes([OPEN]) + string("session") + number(0) + number(WINDOW) + number(PIECE))
        while (p := t.receive())[0] == OPEN:
            self.handle(p)
        if p[0] == NOT_OPENED:
            raise SSHError("The server doesn't start anything: " + clean(Reader(p, 9).text(), False)[:300])
        if p[0] != OPENED:
            raise SSHError(f"The server sent something unexpected ({p[0]})")
        r = Reader(p, 5)
        self.number, self.room, self.piece = r.number(), r.number(), max(1, min(r.number(), PIECE))

    def request(self, name, rest=b"", need=True):
        self.t.send(bytes([REQUEST]) + number(self.number) + string(name) + bytes([need]) + rest)
        while need:
            p = self.t.receive()
            if p[0] in (SUCCESS, FAILURE):
                return p[0] == SUCCESS
            self.handle(p)
            if self.done:
                return False

    def terminal(self, columns, rows, kind="xterm-256color"):
        modes = bytes([53]) + number(1) + bytes([42]) + number(1) + b"\0"      # echo; the text is UTF-8
        self.request("env", string("LANG") + string("C.UTF-8"), False)
        if not self.request("pty-req", string(kind) + number(columns) + number(rows) + number(columns * 8) + number(rows * 16) + string(modes)):
            raise SSHError("The server doesn't give a terminal")

    def resize(self, columns, rows):
        if not self.done:
            self.request("window-change", number(columns) + number(rows) + number(columns * 8) + number(rows * 16), False)

    def start(self, line=None):
        if not (self.request("exec", string(line)) if line else self.request("shell")):
            raise SSHError("The server doesn't start " + ("this command" if line else "a shell"))

    def write(self, data):
        if not self.sent_end and not self.end_after:
            self.waiting += data
            self._flush()

    def end(self):
        """There is nothing more to read for it."""
        self.end_after = True
        self._flush()

    def _flush(self):
        while self.waiting and self.room and not self.done:
            n = min(len(self.waiting), self.room, self.piece)
            self.t.send(bytes([DATA]) + number(self.number) + string(self.waiting[:n]))
            self.waiting = self.waiting[n:]
            self.room -= n
        if self.end_after and not self.waiting and not self.sent_end and not self.done:
            self.sent_end = True
            self.t.send(bytes([EOF]) + number(self.number))

    def handle(self, p):
        kind, r = p[0], Reader(p, 1)
        if kind < OPEN:
            return
        if kind == OPEN:                        # nobody may open something here
            r.string()
            self.t.send(bytes([NOT_OPENED]) + number(r.number()) + number(1) + string("") + string(""))
            return
        if r.number() != 0:
            raise SSHError("The server sent something for a channel that isn't there")
        if kind in (DATA, MORE_DATA):
            error = kind == MORE_DATA and r.number() == 1
            data = r.string()
            self.taken += len(data)
            if self.taken > WINDOW:
                raise SSHError("The server sends more than it may")
            self.on_data(data, error)
            if self.taken > WINDOW // 2:
                self.t.send(bytes([ADJUST]) + number(self.number) + number(self.taken))
                self.taken = 0
        elif kind == ADJUST:
            self.room = min(self.room + r.number(), 0xffffffff)
            self._flush()
        elif kind == REQUEST:
            name, need = r.text(), r.byte()
            if name == "exit-status":
                self.status = r.number()
            elif name == "exit-signal":
                self.signal = clean(r.text(), False)[:20]
            if need:
                self.t.send(bytes([FAILURE]) + number(self.number))
        elif kind == CLOSE:
            if not self.done:
                self.done = True
                self.t.send(bytes([CLOSE]) + number(self.number))

    def poll(self):
        """Handles what has come. Returns whether there was something."""
        any_came = False
        for _ in range(64):                     # and then the user's turn
            if self.done:
                break
            p = self.t.receive(False)
            if p is None:
                break
            any_came = True
            self.handle(p)
        return any_came


def parse_target(text):
    """user, host, port of "ann@server:2222"; what isn't said is None."""
    m = re.match(r"(?:ssh://)?(?:([^@\s]+)@)?(\[[0-9a-fA-F:.]+\]|[^@:\s\[\]/]+)(?::(\d+))?/?$", text.strip())
    if not m or m[2].startswith("-") or m[3] and not 0 < int(m[3]) < 65536:
        raise SSHError(f"This is no address: {text}. It is like ann@server or ann@192.168.1.5:2222")
    return m[1], m[2].strip("[]"), int(m[3]) if m[3] else None
