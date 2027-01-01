"""Other machines with Plan Π. Programs of this one can have their windows there, and theirs can have them here.

    /machines/NAME      a machine: its address and port, the key that both have, and what is allowed
    /far/NAME/windows   the windows that programs of this machine have there; it exists while there is a connection
    /far/NAME/clipboard its clipboard: for programs whose windows are there
    /far/NAME/state     how the connection is
    /far/NAME/stats     what that machine is doing, as its /proc/stats says; whoever writes something into /far/NAME/look
                        gets it once more. It must be allowed there ("stats: yes")
    /far/NAME/moves     there while programs can be moved to that machine, if it allows that; moving.py says how
    /far/log            who came, and who was refused
    /home/spaces/on-NAME     a space whose /windows is that folder: a program started in it shows its windows there

    /far/NAME/apps      the programs that this machine may start there; a line in /far/NAME/start asks for one
    /home/spaces/from-NAME   the space with limits for programs that NAME starts here; their /home/documents is /home/shared/NAME;
                        /requests is where they ask for others (starting.py)

/bin/linkd.py makes the connections. The other machine gets windows, and can't see files. It can start the
programs that its file here lists ("may start"), and no others: /bin/startd.py does that.
"""
import os
import re
import time

import admin
import planpi
import settings
import space_files
from ftp_settings import allowed, load as _load, network, networks
from uhashlib import sha256

ROOT, FAR, LOG = "/machines", "/far", "/far/log"
SERVER, LIMITS = "/bin/linkd.py", "/limits/bin/linkd.py"
STARTER, SHARED = "/bin/startd.py", "/home/shared"
PROGRAM = re.compile(r"/(apps|bin)/[A-Za-z0-9_][A-Za-z0-9_ .-]*\.py$")
NOT_THERE = "machines.py", "spaces.py", "startd.py", "stats.py"    # they need all of this machine; and those with limits of their own
PORT = 5640
LETTERS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"        # none that look like another one: I, L, O, U
KEY_LENGTH = 20                                     # 100 bits: nobody can try them all


class Machine:
    """here: its programs may have windows on this one. there: this machine connects to it, for windows there.
    starts: the programs that it may start on this one, such as /apps/editor.py. stats: it may see what this one is doing.
    moves: programs that run there can move to this one, and go on here (moving.py)."""

    def __init__(self, name, address="", port=PORT, key="", here=False, there=False, starts=(), stats=False, moves=False):
        self.name, self.address, self.port, self.key, self.here, self.there = name, address, port, key, here, there
        self.starts, self.stats, self.moves = list(starts), stats, moves

    def __eq__(self, other):
        return isinstance(other, Machine) and self.__dict__ == other.__dict__

    def same_connection(self, other):
        """Whether nothing differs but what it may start and see."""
        own = {"starts": None, "stats": None, "moves": None}
        return dict(self.__dict__, **own) == dict(other.__dict__, **own)

    def secret(self):
        """(a name for the key, which doesn't give it away; the key for the encryption)"""
        letters = clean_key(self.key)
        return sha256(b"planpi machine, name of the key: " + letters.encode()).digest()[:12], sha256(b"planpi machine, the key: " + letters.encode()).digest()

    def is_at(self, ip):
        return allowed(ip, networks(self.address))


# ---- keys ----
def new_key():
    letters = "".join(LETTERS[b & 31] for b in os.urandom(KEY_LENGTH))
    return "-".join(letters[i:i + 5] for i in range(0, KEY_LENGTH, 5))


def clean_key(text):
    """The letters of a key as somebody has typed it; ValueError if it isn't one."""
    letters = "".join({"O": "0", "I": "1", "L": "1"}.get(c, c) for c in text.upper() if c not in "- ")
    if len(letters) != KEY_LENGTH or any(c not in LETTERS for c in letters):
        raise ValueError(f"a key has {KEY_LENGTH} letters and digits, such as 7K2QF-0M9XA-HR4TC-W8E3Z: \"New key\" makes one on one machine, and the other gets the same")
    return letters


# ---- the files ----
def good_name(name):
    name = name.strip()
    if not re.match(r"[A-Za-z0-9_][A-Za-z0-9_.-]*$", name) or len(name) > 24:
        raise ValueError("a name has up to 24 letters without accents, digits, and _ . -")
    return name


def names():
    out = []
    try:
        for name in sorted(os.listdir(ROOT)):
            try:
                out.append(good_name(name))
            except ValueError:
                pass
    except OSError:
        pass
    return out


def load(name):
    """A Machine, as its file says; what is wrong there allows nothing."""
    values = _load(f"{ROOT}/{name}")
    port = values.get("port", "")
    m = Machine(name, values.get("address", ""), int(port) if port.isdigit() and 0 < int(port) < 65536 else PORT, values.get("key", ""),
                values.get("windows here") == "yes", values.get("windows there") == "yes",
                [p for p in map(str.strip, values.get("may start", "").split(",")) if startable(p)], values.get("stats") == "yes", values.get("may move here") == "yes")
    try:
        clean_key(m.key)
    except ValueError:
        m.here = m.there = False
    try:
        if network(m.address)[1] != 0xFFFFFFFF:
            m.there = False                         # a whole network can come, but one can't connect to it
    except ValueError:
        m.here = m.there = False
    return m


def save(m):
    """ValueError says what is wrong."""
    good_name(m.name)
    clean_key(m.key)
    mask = network(m.address)[1]
    if m.there and mask != 0xFFFFFFFF:
        raise ValueError("to have windows there, it needs the address of one machine, such as 192.168.1.20")
    for path in m.starts:
        if not startable(path):
            raise ValueError(f"{path} can't be started from another machine")
    if m.starts and not m.there:
        raise ValueError("programs that it starts here need their windows there: allow that, too")
    if not 0 < m.port < 65536:
        raise ValueError("a port is a number up to 65535")
    if any(name != m.name and _same_key(load(name), m) for name in names()):
        raise ValueError("another machine has this key already: each needs its own")
    admin.write(f"{ROOT}/{m.name}", f"address: {m.address}\nport: {m.port}\nkey: {m.key}\n"
                  f"windows here: {'yes' if m.here else 'no'}\nwindows there: {'yes' if m.there else 'no'}\n"
                  + (f"may start: {', '.join(m.starts)}\n" if m.starts else "") + ("stats: yes\n" if m.stats else "") + ("may move here: yes\n" if m.moves else ""))
    if m.there:
        make_space(m.name)
    if m.starts:
        guest_space(m.name)
    if (m.starts or m.moves) and running():
        start_starter()


def _same_key(a, b):
    try:
        return clean_key(a.key) == clean_key(b.key)
    except ValueError:
        return False


def remove(name):
    admin.remove(f"{ROOT}/{name}")


def make_space(name):
    """The space for programs that show their windows there, unless there is one with its name."""
    if space_name(name) not in space_files.names():
        space = space_files.Space(comments=[f"# Programs in this space run here, and have their windows on {name}."])
        for what in "windows", "clipboard":
            space.put("/" + what, f"{FAR}/{name}/{what}", space_files.CHANGE)
        space_files.save(space_name(name), space)
    return space_name(name)


# ---- programs that the other machine starts ----
def startable(path):
    """Whether it can be allowed at all."""
    return bool(PROGRAM.match(path)) and ".." not in path and path.rpartition("/")[2] not in NOT_THERE and not os.path.exists("/limits" + path)


def find_program(name):
    """/apps/editor.py, for "editor"; ValueError if there is none."""
    for path in (name, f"/apps/{name}.py", f"/bin/{name}.py", f"/apps/{name}", f"/bin/{name}"):
        if path[:1] == "/" and os.path.isfile(path):
            if not startable(path):
                raise ValueError(f"{name} can't be started from another machine")
            return path
    raise ValueError(f"there is no program {name}")


def guest_space(name):
    """The space for what this machine starts here. It must have limits, whoever has changed it."""
    where = "from-" + name
    if where not in space_files.names():
        space = space_files.Space(comments=[f"# Programs that {name} starts here: their windows are there, and this is all they can use."], limits=space_files.NO_NETWORK)
        space.put("/windows", f"{FAR}/{name}/windows", space_files.CHANGE)
        space.put("/clipboard", f"{FAR}/{name}/clipboard", space_files.CHANGE)
        space.put("/home/documents", f"{SHARED}/{name}", space_files.CHANGE)
        space.hide_others()
        space_files.save(where, space)
    space = space_files.load(where)
    if space.limits and not any(p[0] == "/requests" for p in space.places) and len(space.places) < space_files.MOST:
        space.put("/requests", f"{FAR}/{name}/requests", space_files.CHANGE)       # see starting.py
        space_files.save(where, space)
    if not space.limits:
        raise ValueError(f"/home/spaces/{where} has no limits")
    if ("/windows", f"{FAR}/{name}/windows", space_files.CHANGE) not in space.places:
        raise ValueError(f"/windows in /home/spaces/{where} is not {FAR}/{name}/windows")
    if any(p[1] == f"{SHARED}/{name}" for p in space.places):
        os.makedirs(f"{SHARED}/{name}", exist_ok=True)
    return where


def apps(name):
    """What this machine may start on that one, or None without a connection from it."""
    try:
        with open(f"{FAR}/{name}/apps") as f:
            return [line for line in f.read().split("\n") if line]
    except OSError:
        return None


def why_none(name):
    """What to say if apps() is None or empty."""
    if not running():
        return "connections are off on this machine"
    if not load(name).here:
        return f"programs of {name} may not have windows here: allow that first"
    if apps(name) is None:
        return f"{name} isn't connected to this machine. There, windows on this one must be allowed, and connections be on"
    return f"{name} doesn't allow this machine to start anything. It is chosen there, in Machines"


def ask(name, path):
    """Has it start a program, whose windows come here. ValueError says why not."""
    among = apps(name)
    if not among:
        raise ValueError(why_none(name))
    if path not in among:
        raise ValueError(f"{name} doesn't allow that program")
    number = "%08x" % int.from_bytes(os.urandom(4), "big")
    planpi.append(f"{FAR}/{name}/start", f"{number} {path}\n")
    for _ in range(150):
        time.sleep(0.1)
        try:
            with open(f"{FAR}/{name}/answers") as f:
                for line in f.read().split("\n"):
                    if line[:9] == number + " ":
                        if line[9:]:
                            raise ValueError(f"{name}: {line[9:]}")
                        return
        except OSError:
            pass
        if apps(name) is None:
            break
    raise ValueError(f"{name} doesn't answer")


def space_name(name):
    return "on-" + name


# ---- how it is ----
def state(name):
    """What to say of the connection for windows there."""
    if not running():
        return "off"
    try:
        with open(f"{FAR}/{name}/state") as f:
            return f.read().strip()
    except OSError:
        return "not connected"


def connected(name):
    return state(name) == "connected"


def missing(space):
    """The machine that a program in this space would have its windows on, if there is no connection to it now."""
    try:
        for path, real, _ in space_files.load(space).places:
            if path == "/windows" and real and not os.path.isdir(real):
                return machine_of(real)
    except (OSError, ValueError):
        pass
    return None


def machine_of(path):
    """B, for /far/B/windows; else None."""
    parts = (path or "").split("/")
    return parts[2] if len(parts) == 4 and parts[1] == "far" and parts[3] == "windows" else None


def log(text):
    t = time.localtime()
    try:
        if os.path.exists(LOG) and os.stat(LOG).st_size > 65536:
            with open(LOG) as f:
                old = f.read()
            planpi.replace(LOG, None, old[old.index("\n", len(old) // 2) + 1:])
        planpi.append(LOG, "%d-%02d-%02d %02d:%02d:%02d " % tuple(t[:6]) + "".join(c if c >= " " else "?" for c in text)[:300] + "\n")
    except (OSError, ValueError):
        pass


# ---- the program that makes the connections ----
def running():
    """Its pid, or None."""
    return next((t[0] for t in planpi.tasks() if t[1] == "linkd.py" and t[2] != "dead"), None)


def start():
    """Now, and whenever Plan Π starts."""
    if not os.path.exists(LIMITS):
        raise OSError(f"{LIMITS} is missing, and without it linkd isn't started")
    os.makedirs(FAR, exist_ok=True)
    settings.change("machines", "on")
    if not running():
        planpi.spawn(SERVER)
    if any(m.starts or m.moves for m in map(load, names())):
        start_starter()


def start_starter():
    """It ends by itself when no machine may start anything."""
    if not any(t[1] == "startd.py" and t[2] != "dead" for t in planpi.tasks()):
        planpi.spawn(STARTER, admin=False)


def stop():
    settings.change("machines", "off")
    for _ in range(40):
        if not running():
            return
        time.sleep(0.1)
    if running():
        planpi.kill(running())
