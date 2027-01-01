"""How files were before. snapshots.py [file or folder]: its earlier versions; without one: all snapshots."""
import os
import sys

import planpi
import settings
import snapshot_files
from command import size_text
from starting import NotStarted, start
from window import Window, dialog

path = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else None
if path and snapshot_files.inside(path):
    path = snapshot_files.inside(path)[1]
found = []


def fill():
    global found
    found = (snapshot_files.versions(path) if path else snapshot_files.every())[::-1]
    lines = []
    for one in found:
        size = "" if os.path.isdir(one) else size_text(os.stat(one).st_size)
        lines.append(f"{snapshot_files.when(one)}\t{size or snapshot_files.inside(one)[0][len(snapshot_files.TOP) + 1:]}")
    w["list"].text = "\n".join(lines)
    w["list"].set(selected=0 if found else "")
    if not found:
        w["status"].text = "It is in no snapshot yet" if path else "There are none yet"
    elif path:
        w["status"].text = f"{len(found)} version{'' if len(found) == 1 else 's'}"
    else:
        w["status"].text = f"{len(found)}, each with all files as they were then"
    if not path:
        w["daily"].text = "Each day: " + ("no" if settings.load().get("snapshots") == "off" else "yes")


def look(one):
    try:
        if os.path.isdir(one):
            start("/apps/files.py", one)
        else:
            start("/bin/plumb.py", one) if one.endswith((".png", ".jpg", ".jpeg", ".gif", ".ppm", ".webp", ".docx")) else start("/apps/editor.py", one)
    except NotStarted as e:
        dialog("Snapshots", str(e))


def back(one):
    what = "What is in this folder now stays, but files of the same name are replaced" if os.path.isdir(one) else "The one that is there now is replaced"
    if dialog("Snapshots", f"Bring back {path}\nas it was {snapshot_files.when(one)}?\n{what}.\nA snapshot of now is made first, so nothing is lost.", ("Bring back", "Cancel")) != "Bring back":
        return
    try:
        kept = snapshot_files.bring_back(one)
        fill()
        w["status"].text = "Done. How it was until now: " + kept
    except OSError as e:
        dialog("Snapshots", "That wasn't possible: " + {28: "there is no room.", 13: "only the administrator may change it."}.get(e.errno, str(e)))


w = Window("Earlier: " + os.path.basename(path) if path and path != "/" else "Snapshots", width=430, height=320, x=240, y=100)
w.add("text", "about", path or "How all files were, on these days", x=12, y=12, width=-12, color="blue")
w.add("list", "list", x=12, y=36, width=-12, height=-76, columns="0 -150")
w.add("button", "look", "Look at it", x=12, y=-64, width=104, height=28)
if path:
    w.add("button", "back", "Bring it back", x=124, y=-64, width=124, height=28)
else:
    w.add("button", "now", "Make one now", x=124, y=-64, width=124, height=28)
    w.add("button", "daily", x=256, y=-64, width=124, height=28)
w.add("text", "status", x=12, y=-26, width=-12, height=16, color="grey")
w.set(focus="list")
fill()
for event in w.events():
    number = w["list"].get("selected", "")
    one = found[int(number)] if number.isdigit() and int(number) < len(found) else None
    if event.kind == "open" and event.name == "list" and event.values[0] < len(found):
        look(found[event.values[0]])
    elif event.kind != "click":
        continue
    elif event.name == "look" and one:
        look(one)
    elif event.name == "back" and one:
        back(one)
    elif event.name == "now":
        try:
            planpi.snapshot()
            fill()
        except OSError as e:
            dialog("Snapshots", {28: "The disk has no room for one.", 19: "There is no disk that can hold any."}.get(e.errno, str(e)))
    elif event.name == "daily":
        settings.change("snapshots", "daily" if settings.load().get("snapshots") == "off" else "off")
        fill()
