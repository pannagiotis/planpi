"""faces: who has written to you. Each new message in your mail shows the face of its sender.

The first time it asks for your mail address and password, and finds the server. All of it is files:

    /home/faces/people/ann@example.com.png   a face; ann.png and example.com.png work, too
    /home/faces/mail/NAME                    a message: lines with from, address, subject and time
    /home/faces/account                      the server, the address, and the password if it may be kept"""
import os
import re
import sys

import _image
import notice
import planpi
from gallery import KINDS, choose, small
from mailaccount import advice, load, servers
from window import Window, dialog

PEOPLE, MAIL, STATE, ACCOUNT = "/home/faces/people", "/home/faces/mail", "/home/faces/state", "/home/faces/account"
CELL_W, CELL_H, FACE = 104, 108, 64
TOP, BELOW = 34, 84                             # the lines above and below the faces
COLORS = "#2F6FD0", "#2E9E50", "#8A50C0", "#C0503C", "#B07020", "#30808E", "#A04078", "#50606E"


# ---- faces ----
def picture_of(address):
    """The file with the face of an address: its own, that of the name before the @, or that of the domain."""
    address = address.lower()
    try:
        files = {f.lower(): f for f in os.listdir(PEOPLE)}
    except OSError:
        return None
    name, _, domain = address.partition("@")
    for one in (address, name, domain):
        for kind in KINDS if one else ():
            if one + kind in files:
                return f"{PEOPLE}/{files[one + kind]}"
    return None


def square(path):
    """The middle of a picture in the size of a face, as a PPM file, or None."""
    try:
        if os.stat(path).st_size > 8 << 20:
            return None
        with open(path, "rb") as f:
            data = f.read()
        width, height, _ = _image.size(data)
        share = FACE / min(width, height)
        w, h = max(FACE, round(width * share)), max(FACE, round(height * share))
        return _image.ppm(data, w, h, 0xFFFFFF, ((w - FACE) // 2, (h - FACE) // 2, FACE, FACE))
    except (OSError, ValueError, TypeError, MemoryError):
        return None


def set_picture(address, path):
    """Makes a picture the face of an address."""
    os.makedirs(PEOPLE, exist_ok=True)
    name = address.lower().replace("/", "-").lstrip(".")
    with open(path, "rb") as f:
        data = f.read()
    for kind in KINDS:
        if os.path.exists(f"{PEOPLE}/{name}{kind}"):
            os.remove(f"{PEOPLE}/{name}{kind}")
    with open(f"{PEOPLE}/{name}{os.path.splitext(path)[1].lower()}", "wb") as f:
        f.write(data)


def initials(name):
    words = [w for w in re.split(r"[\s._@-]+", name) if w and w[0].isalnum()]
    return (words[0][0] + (words[1][0] if len(words) > 1 and "@" not in name else "") if words else "?").upper()


class Faces:
    def __init__(self):
        for folder in PEOPLE, MAIL, STATE:
            os.makedirs(folder, exist_ok=True)
        self.w = Window("faces", width=4 * CELL_W + 16, height=2 * CELL_H + TOP + BELOW + 8)
        self.w.add("text", "status", x=10, y=9, width=-90, height=16)
        self.w.add("button", "setup", "Setup", x=-76, y=4, width=70, height=26)
        self.board = self.w.add("drawing", "faces", x=0, y=TOP, width=0, height=-BELOW, scrolls="yes", background="#FFFFFF")
        self.w.add("text", "who", x=10, y=-BELOW + 8, width=-10, height=16)
        self.w.add("text", "what", x=10, y=-BELOW + 26, width=-10, height=16, color="grey")
        for name, text, x, width in ("picture", "Picture...", 10, 100), ("remove", "Remove", 118, 80), ("all", "Remove all", 206, 104):
            self.w.add("button", name, text, x=x, y=-34, width=width, height=26)
        self.pid = self.pipe = None             # of /bin/facesd.py
        self.messages, self.chosen = [], None
        self.pictures = {}                      # path: (its changes(), the name of the small one, or None)
        self.made = 0
        self.seen = None
        self.told = ""
        from fonts import get
        self.name_font, self.letters = get("sans"), get("sans-bold")

    # ---- the mail ----
    def connect(self, account):
        """Starts to look for mail with this account."""
        self.disconnect()
        try:
            os.remove(STATE + "/status")
        except OSError:
            pass
        _, pids, self.pipe = planpi.shell("/bin/facesd.py", "/", STATE + "/output", True)
        if not pids:
            raise OSError("/bin/facesd.py can't be started")
        self.pid = pids[0]
        planpi.feed(self.pipe, f"{account['server']}\n{account['user']}\n{account['password']}\n")

    def disconnect(self):
        if self.pid:
            planpi.feed(self.pipe, None)
            if planpi.running(self.pid):
                planpi.kill(self.pid)
            self.pid = None

    def read(self):
        out = []
        for name in os.listdir(MAIL):
            path = f"{MAIL}/{name}"
            if name[0] != "." and not os.path.isdir(path):
                try:
                    out.append((int(os.stat(path).st_mtime), int(name) if name.isdigit() else 0, name, load(path)))
                except OSError:
                    pass                        # it has just gone
        self.messages = [(name, m) for _, _, name, m in sorted(out, key=lambda m: m[:3], reverse=True)]
        if self.chosen not in [name for name, _ in self.messages]:
            self.chosen = None

    # ---- the window ----
    def face(self, address):
        """The name of a small picture in the drawing's folder, or None."""
        path = picture_of(address)
        if not path:
            return None
        seen = planpi.changes(path)
        old = self.pictures.get(path)
        if not old or old[0] != seen:
            ppm, name = square(path), None
            if ppm:
                self.made += 1
                name = f"{self.made}.ppm"
                with open(f"{self.board.folder}/{name}", "wb") as f:
                    f.write(ppm)
            if old and old[1]:
                os.remove(f"{self.board.folder}/{old[1]}")
            old = self.pictures[path] = seen, name
        return old[1]

    def fit(self, text, size, width):
        if self.name_font.widths(text, size)[-1] <= width:
            return text
        while text and self.name_font.widths(text + "\u2026", size)[-1] > width:
            text = text[:-1]
        return text.rstrip() + "\u2026"

    def across(self):
        return max(1, (self.w.size()[0] - 8) // CELL_W)

    def draw(self):
        lines, across = [], self.across()
        for i, (name, m) in enumerate(self.messages):
            x, y = 6 + i % across * CELL_W, 6 + i // across * CELL_H
            who, address = m.get("from") or m.get("address") or name, m.get("address", "")
            if name == self.chosen:
                lines.append(f"fill {x} {y} {CELL_W - 4} {CELL_H - 4} #D5E3F8 8")
            left, middle = x + (CELL_W - 4 - FACE) // 2, x + (CELL_W - 4) // 2
            picture = self.face(address)
            if picture:
                lines.append(f"picture {left} {y + 6} {FACE} {FACE} {picture}")
            else:
                shade = COLORS[sum((address or who).lower().encode()) % len(COLORS)]
                text = initials(who)
                lines.append(f"fill {left} {y + 6} {FACE} {FACE} {shade} 10")
                lines.append(f"text {round(middle - self.letters.widths(text, 300)[-1] / 2)} {y + 49} 300 sans-bold #FFFFFF {text}")
            for text, size, below, ink in (who, 120, 84, "#202428"), (m.get("time", ""), 100, 97, "#808890"):
                text = self.fit(text, size, CELL_W - 10)
                if text:
                    lines.append(f"text {round(middle - self.name_font.widths(text, size)[-1] / 2)} {y + below} {size} sans {ink} {text}")
            lines.append(f"hand {x} {y} {CELL_W - 4} {CELL_H - 4}")
        if not lines:
            lines.append("text 20 40 150 sans #808890 Nobody has written.")
        self.board.set(long=(len(self.messages) + across - 1) // across * CELL_H + 8)
        self.board.text = "\n".join(lines)
        m = dict(self.messages).get(self.chosen)
        address = m.get("address", "") if m else ""
        self.show("who", "" if not m else (m.get("from", "") if m.get("from") != address else "") + (f" <{address}>" if address else ""))
        self.show("what", m.get("subject") or "(no subject)" if m else "")

    def show(self, part, text):
        text = text.strip()
        room = (self.w.size()[0] - (100 if part == "status" else 20)) // 8
        text = text if len(text) <= room else text[:room - 1] + "\u2026"
        if self.w[part].text != text:
            self.w[part].text = text

    def tell(self):
        n = len(self.messages)
        status = load(STATE + "/status")
        text = f"{n} new" if n else "Nothing new"
        if not self.pid:
            text += ". Setup connects your mail."
        elif not planpi.running(self.pid) and status.get("state") in (None, "trying", "on"):
            text = "The connection has ended. Setup starts it again."
        elif status.get("state") == "on":
            text += ". " + status.get("text", "")
        elif status:
            text = status.get("text", "")
        self.show("status", text)
        title = f"faces ({n})" if n else "faces"
        if title != self.told:
            self.told = title
            self.w.set(title=title)

    def update(self):
        seen = planpi.changes(MAIL), planpi.changes(PEOPLE)
        if seen != self.seen:
            self.seen = seen
            self.read()
            self.draw()
        self.tell()

    # ---- what the user does ----
    def remove(self, names):
        for name in names:
            try:
                os.remove(f"{MAIL}/{name}")
            except OSError:
                pass

    def picture(self):
        address = dict(self.messages)[self.chosen].get("address", "")
        if not address:
            return dialog("faces", "This message doesn't say from which address it is.")
        path = choose(f"The face of {address}", "Use")
        if path and small(path):
            set_picture(address, path)

    def event(self, e):
        if e.kind == "press" and e.name == "faces":
            across, (x, y) = self.across(), e.values
            column, i = (x - 6) // CELL_W, (y - 6) // CELL_H * across + (x - 6) // CELL_W
            self.chosen = self.messages[i][0] if 0 <= column < across and 0 <= i < len(self.messages) else None
            self.draw()
        elif e.kind == "resize":
            self.draw()
        elif e.kind == "click" and e.name == "setup":
            self.setup()
        elif e.kind == "click" and e.name == "all":
            if self.messages and dialog("faces", "Remove all faces? The messages stay in your mail.", ("Remove", "Cancel")) == "Remove":
                self.remove([name for name, _ in self.messages])
        elif e.kind == "click" and not self.chosen:
            dialog("faces", "Click on a face first.")
        elif e.kind == "click" and e.name == "remove" or e.kind == "key" and e.values[0] == planpi.DELETE and self.chosen:
            self.remove([self.chosen])
        elif e.kind == "click" and e.name == "picture":
            self.picture()

    def setup(self, password=False):
        """Asks for the account, and closes when the server has taken it. password: only that is missing."""
        old = load(ACCOUNT)
        w = Window("faces: your mail", width=520, height=330, resizable="no", place="center")
        try:
            keep = "password" in old
            w.add("text", "t0", "faces shows who has written to you. It only looks: messages stay unread.", x=16, y=14, width=-16)
            for name, title, y in ("address", "Mail address", 52), ("password", "Password", 86), ("server", "Server", 120):
                w.add("text", "t " + name, title, x=16, y=y + 5, color="blue")
                w.add("field", name, {"address": old.get("user", ""), "server": old.get("server", "") if old.get("own") == "yes" else ""}.get(name, ""),
                      x=130, y=y, width=-16, height=26, secret="yes" if name == "password" else None)
            w.add("text", "advice", advice(old.get("user", "")), x=130, y=154, width=-16, height=48, color="grey")
            w.add("text", "result", x=16, y=208, width=-16, height=32, color="red")
            w.add("text", "notice", notice.MAIL, x=16, y=-88, width=-16, height=32, color="red")
            w.add("button", "keep", "Password: " + ("keep it" if keep else "ask each time"), x=16, y=-40, width=200, height=28)
            w.add("button", "ok", "Connect", x=-112, y=-40, width=96, height=28)
            w.set(focus="password" if password else "address")
            trying = None                       # the account that is being tried
            for e in w.events(every=0.3):
                if e.kind == "change" and e.name == "address":
                    if w["advice"].text != advice(w["address"].text):
                        w["advice"].text = advice(w["address"].text)
                elif e.kind == "click" and e.name == "keep":
                    if keep or dialog("faces", "The password will be in the file /home/faces/account, as it is. Whoever can read\nthis disk can read it. The browser can't. Keep it there?", ("Keep it", "Cancel")) == "Keep it":
                        keep = not keep
                        w["keep"].text = "Password: " + ("keep it" if keep else "ask each time")
                elif e.kind == "enter" or e.kind == "click" and e.name == "ok":
                    address, server = w["address"].text.strip(), w["server"].text.strip()
                    secret = w["password"].text or (old.get("password", "") if address == old.get("user") else "")
                    if not re.match(r"[^@\s]+@[^@\s]+\.[^@\s]+$", address):
                        w["result"].text = "A mail address looks like ann@example.com."
                    elif not secret:
                        w["result"].text = "The password is missing."
                    elif not re.match(r"[A-Za-z0-9.:\s-]*$", server):
                        w["result"].text = "A server looks like imap.example.com, or imap.example.com:993."
                    else:
                        trying = {"server": server or servers(address), "own": "yes" if server else "no", "user": address, "password": secret}
                        w["result"].text = "Connecting..."
                        self.connect(trying)
                if trying:
                    status = load(STATE + "/status")
                    if status.get("state") == "on":
                        trying["server"] = status["server"]     # the one that was there
                        self.save(trying, keep)
                        return
                    text = status.get("text", "") if planpi.running(self.pid) or status.get("state") == "refused" else "The connection has ended."
                    if status.get("state") in ("refused", "waiting") or not planpi.running(self.pid):
                        self.disconnect()
                        trying = None
                    if text and w["result"].text != text:
                        w["result"].text = text.replace(" I'll try again.", "")
            if trying:
                self.disconnect()               # the window was closed meanwhile
        finally:
            w.close()
        if not self.pid and "password" in old:  # as it was before
            self.connect(old)

    def save(self, account, keep):
        lines = [f"{name}: {account[name]}" for name in ("server", "own", "user") + (("password",) if keep else ())]
        planpi.replace(ACCOUNT, None, "\n".join(lines) + "\n")

    def run(self):
        account = load(ACCOUNT)
        try:
            if account.get("password"):
                self.connect(account)
            self.update()
            if not account.get("password"):
                self.setup(password=bool(account))
            for e in self.w.events(every=1):
                if e.kind != "tick":
                    self.event(e)
                self.update()
        finally:
            self.disconnect()


if __name__ == "__main__":
    if "--help" in sys.argv:
        sys.exit(print(__doc__))
    if any(t[1] == "faces.py" and t[0] != os.getpid() for t in planpi.tasks()):
        dialog("faces", "faces is open already.")
    else:
        Faces().run()
