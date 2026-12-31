"""The FTP server: on or off, who may connect, and their passwords. It changes the files in /ftp."""
import sys

import notice
import planpi
import ftp_settings as ftp
from window import Window, dialog

if not planpi.admin():                       # who may connect is for the administrator to say
    try:
        planpi.spawn(__file__, admin=True)
    except PermissionError:
        pass
    sys.exit()

w = Window("FTP server", width=560, height=604, resizable="no", x=200, y=60)
w.add("text", "state", x=16, y=17, width=400, height=16)
w.add("button", "switch", x=-126, y=10, width=110, height=30)
w.add("text", "t1", "Addresses that may connect; nobody else can", x=16, y=52, color="blue")
w.add("field", "allow", x=16, y=72, width=420, height=26)
w.add("button", "save", "Save", x=-116, y=71, width=100, height=28)
w.add("text", "t2", "Such as 192.168.1.20 or 192.168.1.0/24, with spaces between them.\n10.0.2.2 is the computer that Plan Π runs on.", x=16, y=104, width=-16, height=32, color="grey")
w.add("text", "t3", "Users", x=16, y=150, color="blue")
w.add("list", "users", x=16, y=170, width=-126, height=78, columns="120 200 0")
w.add("button", "remove", "Remove", x=-116, y=170, width=100, height=28)
w.add("text", "t4", "New user, or changes to one", x=16, y=262, color="blue")
for name, text, x, width in ("name", "Name", 16, 130), ("password", "Password", 154, 150), ("folder", "Folder", 312, 232):
    w.add("text", name + " title", text, x=x, y=282, color="grey")
    w.add("field", name, ftp.FILES if name == "folder" else "", x=x, y=300, width=width, height=26, secret="yes" if name == "password" else None)
w.add("button", "write", "May change files", x=16, y=334, width=170, height=28)
w.add("button", "keep", "Save the user", x=-146, y=334, width=130, height=28)
w.add("text", "t5", "What happened", x=16, y=374, color="blue")
w.add("list", "log", x=16, y=394, width=-16, height=74)
w.add("text", "t6", "Address of the computer that runs QEMU", x=16, y=480, color="blue")
w.add("text", "t7", "Only needed for connections from other\ncomputers, such as 192.168.1.10", x=200, y=496, width=-16, height=32, color="grey")
w.add("field", "address", x=16, y=498, width=170, height=26)
w.add("text", "t8", "Encryption (TLS)", x=16, y=538, color="blue")
w.add("button", "tls", x=160, y=532, width=250, height=28)
w.add("text", "certificate", "", x=16, y=564, width=-16, height=16, color="grey")
w.add("text", "notice", notice.REMOTE.replace("\n", " "), x=16, y=582, width=-16, height=16, color="red")
w.set(focus="allow")
write = True
names = []


def show():
    global names
    on = ftp.running()
    allow = ftp.load().get("allow", "")
    names = ftp.user_names()
    text = "The server is off" if not on else "The server is on" if allow and names else "On, but " + ("there are no users yet" if allow else "nobody may connect yet")
    if w["state"].text != text:
        w["state"].text = text
        w["state"].set(color="green" if on else "grey")
        w["switch"].text = "Turn off" if on else "Turn on"
    text = "Everybody must encrypt" if ftp.load().get("tls") == "only" else "Also without, if they can't"
    if w["tls"].text != text:
        w["tls"].text = text
    text = ftp.fingerprint()
    text = f"Certificate (SHA-256): {text[:29]}... \"ftp\" shows all" if text else ""
    if w["certificate"].text != text:
        w["certificate"].text = text
    lines = []
    for name in names:
        user = ftp.load(f"{ftp.USERS}/{name}")
        lines.append(f"{name}\t{user.get('folder', '')}\t{'changes' if user.get('write') == 'yes' else 'reads'}")
    if w["users"].text != "\n".join(lines):
        w["users"].text = "\n".join(lines)
    try:
        with open(ftp.STATE + "/log") as f:
            last = f.read()[-4000:].rstrip("\n").split("\n")[-20:]
    except OSError:
        last = []
    if w["log"].text != "\n".join(reversed(last)):
        w["log"].text = "\n".join(reversed(last))


def save_addresses():
    own = w["address"].text.strip()
    if own:
        ftp.network(own + "/32")
    ftp.change("address", own)
    words = w["allow"].text.replace(",", " ").split()
    for word in words:
        ftp.network(word)
    ftp.change("allow", " ".join(words))
    w["save"].text = "Saved"


def save_user():
    folder = w["folder"].text.strip() or ftp.FILES
    if write and folder == "/" and dialog("FTP server", "With the folder / this user can change all of Plan Π, also its\nprograms and settings. Is that what you want?", ("Yes", "Cancel")) != "Yes":
        return
    ftp.set_user(w["name"].text.strip(), w["password"].text, folder, write)
    w["name"].text = w["password"].text = ""


w["allow"].text = ftp.load().get("allow", "")
w["address"].text = ftp.load().get("address", "")
show()
for event in w.events(every=2):
    kind, name = event.kind, event.name
    try:
        if kind == "change" and name in ("allow", "address"):
            w["save"].text = "Save"
        elif kind == "enter" and name in ("allow", "address") or kind == "click" and name == "save":
            save_addresses()
        elif kind == "click" and name == "switch":
            if ftp.running():
                w["switch"].text = "..."
                ftp.stop()
            else:
                save_addresses()
                ftp.start()
        elif kind == "click" and name == "tls":
            ftp.change("tls", "also" if ftp.load().get("tls") == "only" else "only")
        elif kind == "click" and name == "write":
            write = not write
            w["write"].text = "May change files" if write else "Can only read"
        elif kind == "enter" or kind == "click" and name == "keep":
            save_user()
        elif kind == "select" and name == "users" and event.values[0] < len(names):
            user = ftp.load(f"{ftp.USERS}/{names[event.values[0]]}")
            w["name"].text, w["folder"].text = names[event.values[0]], user.get("folder", ftp.FILES)
            write = user.get("write") == "yes"
            w["write"].text = "May change files" if write else "Can only read"
        elif kind == "click" and name == "remove":
            chosen = w["users"].get("selected", "")
            if chosen.isdigit() and int(chosen) < len(names) and dialog("FTP server", f"Remove the user {names[int(chosen)]}? The files stay.", ("Remove", "Cancel")) == "Remove":
                ftp.remove_user(names[int(chosen)])
    except ValueError as e:
        text = str(e)
        dialog("FTP server", text[:1].upper() + text[1:] + ".")
    except OSError as e:
        dialog("FTP server", f"This could not be done: {e}")
    if kind != "change":
        show()
