"""The settings of the FTP server, /bin/ftpd.py. They are files:

    /ftp/settings       who may connect, and the ports
    /ftp/users/NAME     the password (not readable from it), the folder that this user sees, and whether files may be changed
    /ftp/certificate    what it shows to others, so that they can encrypt; /ftp/key/key belongs to it, and is hidden from other programs
    /ftp/state/log      who came, and what they did
    /limits/bin/ftpd.py the folders that the server can reach at all: made from those of the users
"""
import os
import re
import time
from binascii import hexlify

import planpi
import settings
from uhashlib import sha256

SETTINGS, USERS, STATE, FILES = "/ftp/settings", "/ftp/users", "/ftp/state", "/ftp/files"
CERTIFICATE, KEY = "/ftp/certificate", "/ftp/key/key"
SERVER, LIMITS = "/bin/ftpd.py", "/limits/bin/ftpd.py"
ROUNDS = 3000


def load(path=SETTINGS):
    out = {}
    try:
        with open(path) as f:
            for line in f:
                name, colon, value = line.partition(":")
                if colon and name[:1] != "#":
                    out[name.strip()] = value.strip()
    except (OSError, UnicodeError):
        pass
    return out


def change(name, value):
    try:
        with open(SETTINGS) as f:
            lines = f.read().rstrip("\n").split("\n")
    except OSError:
        lines = []
    for i, line in enumerate(lines):
        if line.startswith(name + ":"):
            lines[i] = f"{name}: {value}"
            break
    else:
        lines.append(f"{name}: {value}")
    os.makedirs("/ftp", exist_ok=True)
    planpi.replace(SETTINGS, None, "\n".join(lines) + "\n")


# ---- addresses ----
def network(text):
    """(address, mask) of "1.2.3.4" or "1.2.3.0/24" as numbers; ValueError if it isn't one."""
    address, slash, bits = text.partition("/")
    parts = address.split(".")
    if len(parts) != 4 or not all(p.isdigit() and len(p) < 4 and int(p) < 256 for p in parts) or slash and not (bits.isdigit() and int(bits) <= 32):
        raise ValueError(f"{text} is not an address such as 192.168.1.20 or 192.168.1.0/24")
    mask = 0xFFFFFFFF << 32 - (int(bits) if slash else 32) & 0xFFFFFFFF
    n = 0
    for p in parts:
        n = n << 8 | int(p)
    return n & mask, mask


def networks(text):
    """All that are written well: a mistake must not let more in."""
    out = []
    for word in text.replace(",", " ").split():
        try:
            out.append(network(word))
        except ValueError:
            pass
    return out


def allowed(ip, among):
    n = network(ip)[0]
    return any(n & mask == address for address, mask in among)


# ---- users ----
def digest(password, salt, rounds=ROUNDS):
    """Slow on purpose: who gets the file can't try many passwords quickly."""
    key = (salt + ":" + password).encode()
    h = b""
    for _ in range(rounds):
        h = sha256(h + key).digest()
    return hexlify(h).decode()


def right_password(user, password):
    """user: what load() says of one, or {}."""
    rounds, _, rest = user.get("password", "").partition(" ")
    salt, _, known = rest.partition(" ")
    ok = rounds.isdigit() and 0 < int(rounds) <= 100000 and len(known) == 64
    made = digest(password, salt if ok else "0", int(rounds) if ok else ROUNDS)     # as long for a user that isn't there
    wrong = 0
    for a, b in zip(made, known if ok else made[::-1]):
        wrong |= ord(a) ^ ord(b)
    return ok and not wrong


def user_names():
    try:
        return sorted(n for n in os.listdir(USERS) if good_name(n))
    except OSError:
        return []


def good_name(name):
    return bool(re.match(r"[A-Za-z0-9_][A-Za-z0-9_.-]*$", name)) and len(name) <= 32


def set_user(name, password, folder=FILES, write=True):
    """Makes or changes one; ValueError says what is wrong. Without a password, it keeps the one it has."""
    if not good_name(name):
        raise ValueError("a name has letters without accents, digits, and _ . -")
    old = load(f"{USERS}/{name}").get("password")
    if password:
        if len(password) < 6:
            raise ValueError("the password needs at least 6 characters")
        salt = hexlify(os.urandom(12)).decode()
        old = f"{ROUNDS} {salt} {digest(password, salt)}"
    elif not old:
        raise ValueError("a new user needs a password")
    folder = os.path.abspath(folder or FILES)
    if len(folder) > 90 or " " in folder or "\n" in folder:
        raise ValueError("the path of the folder can't have spaces, or more than 90 characters")
    os.makedirs(folder, exist_ok=True)
    os.makedirs(USERS, exist_ok=True)
    planpi.replace(f"{USERS}/{name}", None, f"password: {old}\nfolder: {folder}\nwrite: {'yes' if write else 'no'}\n")
    limit()


def remove_user(name):
    os.remove(f"{USERS}/{name}")
    limit()


def limit():
    """The server gets the folders of its users and nothing else. It is started again if that changes, or its certificate."""
    new = certificate()
    reads, writes = [], [STATE]
    for name in user_names():
        user = load(f"{USERS}/{name}")
        folder = user.get("folder", FILES)
        for among in (reads, writes) if user.get("write") == "yes" else (reads,):
            if folder not in among:
                among.append(folder)
    text = (f"read: /lib /home/settings {SETTINGS} {USERS} {STATE} {CERTIFICATE} /ftp/key {' '.join(reads)}".rstrip() + f"\nwrite: {' '.join(writes)}\nnetwork: yes\n")
    try:
        with open(LIMITS) as f:
            if f.read() == text and not new:
                return
    except OSError:
        pass
    os.makedirs(os.path.dirname(LIMITS), exist_ok=True)
    planpi.replace(LIMITS, None, text)
    if running():
        stop()
        start()


# ---- encryption ----
def certificate():
    """Makes one, if there is none: signed by nobody else, so clients ask once whether it is the right one. Returns whether it did."""
    if os.path.exists(CERTIFICATE) and os.path.exists(KEY):
        return False
    import _tls
    made, key = _tls.make_certificate("planpi")
    os.makedirs("/ftp/key", exist_ok=True)
    planpi.replace(KEY, None, key)
    planpi.replace(CERTIFICATE, None, made)
    return True


def fingerprint(path=CERTIFICATE):
    """As clients show it; "" if there is none."""
    try:
        with open(path, "rb") as f:
            return readable(sha256(f.read()).digest())
    except OSError:
        return ""


def readable(digest):
    return ":".join(["%02X" % b for b in digest])


# ---- the server ----
def running():
    """Its pid, or None."""
    return next((t[0] for t in planpi.tasks() if t[1] == "ftpd.py" and t[2] != "dead"), None)


def start():
    """Now, and whenever Plan Π starts."""
    for folder in STATE, FILES, USERS:
        os.makedirs(folder, exist_ok=True)
    limit()                                         # never without them
    settings.change("ftp", "on")
    if not running():
        planpi.spawn(SERVER)


def stop():
    settings.change("ftp", "off")
    for _ in range(40):                             # it looks at the setting every second
        if not running():
            return
        time.sleep(0.1)
    if running():
        planpi.kill(running())
