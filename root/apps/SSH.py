"""Asks for the other computer, and logs in there, or shows its files: /bin/ssh.py and /bin/far.py do that."""
import os

import notice
import planpi
from sshlib import SSHError, parse_target
from window import Window

LAST = "/home/ssh/last"
CHANGES = " (can be changed)"                   # at the end of a note about a folder that isn't only to read
NOTES = "/home/ssh/far"                         # of far: where its folders are from

READ_ONLY, READ_SAVE = "Only read", "Read and save"


def read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""


def far(user, host, port, folder, changes):
    """Starts far. Returns its folder here, and the number of its task; or 0 if it is here already."""
    name = folder.rstrip("/").rpartition("/")[2].lstrip(".-~") or host
    there = f"{user}@{host}:"
    n, first = 1, name
    while os.path.exists("/far/" + name):
        note = read(f"{NOTES}/{name}")
        same = note.endswith(CHANGES) == changes
        note = note.removesuffix(CHANGES)
        if same and note.startswith(there) and folder and note[len(there):].partition(" (port ")[0].endswith("/" + folder.strip("/")):
            return "/far/" + name, 0
        n += 1
        name = f"{first}-{n}"
    return "/far/" + name, planpi.spawn("/bin/far.py", *(["-w"] if changes else []), "-p", str(port or 22), there + folder, name)


def main():
    last = read(LAST)
    w = Window("SSH", width=440, height=256, resizable="no", place="center")
    w.add("text", "label", "Another computer:", x=16, y=16, width=-16)
    w.add("field", "target", last, x=16, y=40, width=-16, select=1 if last else None)
    w.add("text", "note", "For example ann@192.168.1.5 or ann@server:2222", x=16, y=72, width=-16, color="grey")
    w.add("text", "label2", "For its files: which folder? Empty: your home there", x=16, y=104, width=-16)
    w.add("field", "folder", x=16, y=128, width=-16)
    w.add("button", "changes", READ_ONLY, x=16, y=168, width=136, height=28)
    w.add("button", "files", "Its files", x=248, y=168, width=88, height=28)
    w.add("button", "ok", "Log in", x=344, y=168, width=80, height=28)
    w.add("text", "notice", notice.REMOTE, x=16, y=210, width=-16, height=32, color="red")
    w.set(focus="target")

    def say(text, color="grey"):
        w["note"].set(color=color)
        w["note"].text = text
    path, task = None, 0
    for e in w.events(every=0.5):
        if path and not (task and planpi.running(task)):     # far goes on in the background, or has given up
            if os.path.isdir(path):
                w.close()
                planpi.spawn("/apps/files.py", path)
                return
            path = None
            say("It didn't work", "red")
        if e.kind == "click" and e.name == "changes":
            changes = w["changes"].text == READ_ONLY
            w["changes"].text = READ_SAVE if changes else READ_ONLY
            say("Programs can change and delete what is there" if changes else "Its files can be read, not changed")
            continue
        if e.kind in ("click", "enter") and not path:
            files = e.name == ("files" if e.kind == "click" else "folder")
            target = w["target"].text.strip()
            try:
                user, host, port = parse_target(target)
                if not user:
                    raise SSHError("Say who you are there: ann@" + target)
            except SSHError as error:
                say(str(error), "red")
                continue
            try:
                with open(LAST, "w") as f:
                    f.write(target + "\n")
            except OSError:
                pass
            if files:
                path, task = far(user, host, port, w["folder"].text.strip(), w["changes"].text == READ_SAVE)
                say("Connecting...")
                continue
            w.close()
            planpi.spawn("/bin/ssh.py", target)
            return


main()
