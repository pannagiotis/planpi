"""The file manager. files.py [folder]"""
import os
import sys
import time

import planpi
import snapshot_files
from command import copy_tree, inside, move_tree, size_text
from starting import NotStarted, shared_file, start
from window import Window, dialog

CLIPBOARD = shared_file("files-clipboard", "/windows/.clipboard")       # "copy" or "cut", then a path on each line; for all Files windows
BUTTONS = "Up", "New folder", "New file", "Copy", "Cut", "Paste", "Rename", "Delete", "Days back"
MENU = "Open", "Edit as text", "Run", "Run as administrator", "Run in a space", "Copy", "Cut", "Paste", "Rename", "Delete", "Select all", "Earlier versions", "Days back", "Bring back", "Show or hide .files"

PICTURES = ".ppm", ".png", ".jpg", ".jpeg", ".gif", ".webp"
folder = "/"
names = []                              # what each line of the list is
shown = places = None
sort_by, backwards, hidden = 0, False, False


def full(name):
    return os.path.normpath(os.path.join(folder, name))


def icon(name, is_folder):
    return ("up" if name == ".." else "folder" if is_folder else "program" if name.endswith(".py")
            else "picture" if name.lower().endswith(PICTURES) else "file")


def fill(select=None):
    """Lists the folder, and keeps the same names selected unless others are given."""
    global names, shown, places
    if select is None:
        select = chosen()
    items = []
    try:
        found = os.listdir(folder)
    except OSError:
        return go("/")
    for name in found:
        try:
            info = os.stat(full(name))
        except OSError:
            continue                    # just deleted
        is_folder = os.path.isdir(full(name))
        if hidden or name[0] != ".":
            items.append((name, is_folder, info.st_size, info.st_mtime))
    keys = (lambda i: i[0].lower()), (lambda i: i[2]), (lambda i: i[3])
    items.sort(key=lambda i: i[0].lower())
    items.sort(key=keys[sort_by], reverse=backwards)
    items.sort(key=lambda i: not i[1])  # folders first
    if folder != "/":
        items.insert(0, ("..", True, 0, None))
    lines = ["\t".join((icon(n, d), n, "" if d else size_text(size),
                        time.strftime("%d.%m.%Y %H:%M", time.localtime(when)) if when is not None else ""))
             for n, d, size, when in items]
    names = [i[0] for i in items]
    selected = " ".join(str(i) for i, n in enumerate(names) if n in select)
    if (folder, lines, selected) != shown:
        change_list(lines, selected)
        shown = folder, lines, selected
    try:
        top = ["/"] + sorted("/" + n for n in os.listdir("/") if os.path.isdir("/" + n) and n[0] != ".")
    except OSError:
        top = ["/"]
    if top != places:
        places = top
        w["places"].text = "\n".join("folder\t" + p for p in places)
    status()


def change_list(lines, selected):
    from window import change
    change(w["list"].folder, "\n".join(lines), selected=selected)


def chosen():
    """The selected names, without "..". """
    if not names:
        return []
    numbers = [int(n) for n in w["list"].get("selected", "").split() if n.isdigit()]
    return [names[n] for n in numbers if n < len(names) and names[n] != ".."]


def status(message=None):
    if message is None:
        selected = chosen()
        files = [n for n in selected if os.path.isfile(full(n))]
        info = os.statvfs("/")
        count = len(names) - (folder != "/")
        message = f"{len(selected)} of {count} selected" if selected else f"{count} item{'' if count == 1 else 's'}"
        if files:
            message += ", " + size_text(sum(os.stat(full(n)).st_size for n in files))
        message += f"   {size_text(info[0] * info[3])} free"
    w["status"].text = message


def go(path, select=()):
    global folder
    folder = path
    past = snapshot_files.inside(path)
    w.set(title=f"Files: {past[1]}, as it was {snapshot_files.when(past[0])}" if past else "Files: " + path)
    w["path"].text = path
    fill(select)


def wrapped(text):
    lines = [""]
    for word in text.split(" "):
        if len(lines[-1]) + len(word) > 56:
            lines.append("")
        lines[-1] = (lines[-1] + " " + word).strip()
    return "\n".join(lines) + "."


def start_program(*what):
    try:
        start(*what)
    except NotStarted as e:
        dialog("Files", wrapped(str(e)))


def problem(what, e):
    reasons = {2: "it isn't there any more", 13: "only the administrator may do that. The menu\nof Plan Π can start Files as administrator: right button", 17: "the name exists already", 28: "there is no room",
               22: "the name is not possible"}
    if planpi.is_far(folder) and e.errno in (5, 13, 110, 121):
        reasons = {5: "its computer can't be reached", 13: "its computer doesn't allow that, or the folder\nis only to read here: see far -w", 110: "its computer doesn't answer",
                   121: "its computer refused; maybe its disk is full"}
    dialog("Files", f"{what}: {reasons.get(e.errno, e)}")


def open_item(name, text=False):
    path = full(name)
    if os.path.isdir(path):
        go(path)
    elif name.lower().endswith(PICTURES) and not text:
        start_program("/apps/pictures.py", path)
    elif name.lower().endswith(".docx") and not text:
        start_program("/apps/writer.py", path)
    elif path.startswith("/apps/") and name.endswith(".py") and not text:
        start_program(path)
    else:
        try:
            if os.stat(path).st_size > 1000000:
                raise ValueError
            with open(path) as f:
                f.read()
        except ValueError:
            dialog("Files", f"{name} is not a text, or it is longer than 1 MB.")
        else:
            start_program("/apps/editor.py", path)


def new_name(title, text, start):
    """Asks for a name until it is a possible one."""
    while True:
        name = dialog(title, text, ("OK", "Cancel"), start)
        if name is None or not name.strip():
            return None
        name = name.strip()
        if "/" not in name and name not in (".", ".."):
            return name
        text = "A name cannot contain a /."


def create(is_folder):
    name = new_name("New folder" if is_folder else "New file", "Name:", "")
    if name is None:
        return
    if os.path.exists(full(name)):
        raise OSError(17)
    if is_folder:
        os.mkdir(full(name))
    else:
        open(full(name), "x").close()
    fill([name])


def rename():
    selected = chosen()
    if len(selected) != 1:
        status("Select one file or folder first.")
        return
    name = new_name("Rename", f"New name for {selected[0]}:", selected[0])
    if name is None or name == selected[0]:
        return
    if os.path.exists(full(name)):
        raise OSError(17)
    os.rename(full(selected[0]), full(name))
    fill([name])


def remember(how):
    selected = chosen()
    if selected:
        planpi.replace(CLIPBOARD, None, "\n".join([f"{how} {planpi.space() or ''}".strip()] + [full(n) for n in selected]))
        status(f"{len(selected)} to {'move' if how == 'cut' else 'copy'}: go to a folder and choose Paste.")


def free_name(name):
    stem, dot, end = name.rpartition(".")
    if not stem:
        stem, dot, end = name, "", ""
    number = 2
    while os.path.exists(full(f"{stem} {number}{dot}{end}")):
        number += 1
    return f"{stem} {number}{dot}{end}"


def paste():
    try:
        with open(CLIPBOARD) as f:
            how, *paths = f.read().split("\n")
    except OSError:
        status("Nothing was copied or cut.")
        return
    how, _, space = how.partition(" ")
    if space != (planpi.space() or ""):      # the names mean something else there
        status("That was copied in " + (f"the space {space}." if space else "no space."))
        return
    done = []
    status("Working...")
    for path in paths:
        name = os.path.basename(path)
        target = full(name)
        if not os.path.exists(path):
            continue
        if path == target and how == "cut":
            continue
        if path != target and inside(target, path):
            dialog("Files", f"{name} cannot go into itself.")
            continue
        if path == target:
            name = free_name(name)
        elif os.path.exists(target):
            answer = dialog("Files", f"{name} exists here already.", ("Replace", "Keep both", "Skip"))
            if answer == "Keep both":
                name = free_name(name)
            elif answer != "Replace":
                continue
            elif os.path.isdir(target) or os.path.isdir(path):
                remove(target)
        if how == "cut":
            move_tree(path, full(name))
        else:
            copy_tree(path, full(name))
        done.append(name)
    if how == "cut":
        planpi.take(CLIPBOARD)
    fill(done)


def remove(path):
    import shutil
    if os.path.isdir(path):
        shutil.rmtree(path)
    else:
        os.remove(path)


def delete():
    selected = chosen()
    if not selected:
        return
    what = "\n".join("    " + n for n in selected[:8]) + (f"\n    and {len(selected) - 8} more" if len(selected) > 8 else "")
    if dialog("Delete", f"Delete for good?\n{what}", ("Delete", "Cancel")) == "Delete":
        for name in selected:
            remove(full(name))
        fill([])


def days_back():
    """This folder, as it was some days ago."""
    past = snapshot_files.inside(folder)
    here = past[1] if past else folder
    text = f"{here}\nHow many days back? 0: how it is now"
    while True:
        days = dialog("Days back", text, ("Go", "Cancel"), "0" if past else "1")
        if days is None:
            return
        if days.strip().isdigit() and int(days) < 36500:
            break
        text = "A number of days, such as 7. 0: how it is now"
    days = int(days)
    if not days:
        while not os.path.isdir(here):          # it is deleted now
            here = os.path.dirname(here)
        return go(here)
    among = snapshot_files.every()
    if not among:
        return dialog("Days back", "There is no snapshot yet. One is made each day,\nand Snapshots in the menu makes one now.")
    one = snapshot_files.days_back(days)
    old = one or among[0]
    there = old + here if here != "/" else old
    if not os.path.isdir(there):
        return dialog("Days back", f"{here}\nisn't in the snapshot of {snapshot_files.when(old)}.")
    go(there)
    status("Only to look at and to copy; the menu has \"Bring back\"." if one else "There is none that old: this is the oldest one.")


def bring_back():
    if not snapshot_files.inside(folder):
        return status("\"Days back\" first: then this brings back what is selected.")
    those = [full(n) for n in chosen()] or [folder]
    where = snapshot_files.inside(those[0])[1]
    if where == "/":
        return status("Open a folder first, or select something.")
    what = where if len(those) == 1 else f"{len(those)} files or folders to {os.path.dirname(where)}"
    if dialog("Bring back", f"Bring back {what}\nas it was {snapshot_files.when(snapshot_files.inside(folder)[0])}?\nFiles of the same name are replaced; others stay.\n"
              "A snapshot of now is made first, so nothing is lost.", ("Bring back", "Cancel")) == "Bring back":
        kept = snapshot_files.bring_back(*those)
        status("Done. How it was until now: " + kept)


def select_all():
    fill([n for n in names if n != ".."])


def do(action):
    global hidden
    selected = chosen()
    try:
        if action == "Up":
            if folder != "/":
                go(os.path.dirname(folder), [os.path.basename(folder)])
        elif action == "New folder":
            create(True)
        elif action == "New file":
            create(False)
        elif action in ("Copy", "Cut"):
            remember(action.lower())
        elif action == "Paste":
            paste()
        elif action == "Rename":
            rename()
        elif action == "Delete":
            delete()
        elif action == "Select all":
            select_all()
        elif action == "Earlier versions":
            start_program("/apps/snapshots.py", full(selected[0]) if selected else folder)
        elif action == "Days back":
            days_back()
        elif action == "Bring back":
            bring_back()
        elif action == "Show or hide .files":
            hidden = not hidden
            fill()
        elif action in ("Open", "Edit as text", "Run", "Run as administrator", "Run in a space"):
            for name in selected[:5]:
                if action == "Run":
                    if name.endswith(".py"):
                        start_program(full(name))
                elif action == "Run as administrator":
                    if name.endswith(".py"):
                        start_program("/bin/sudo.py", full(name))
                elif action == "Run in a space":
                    if name.endswith(".py"):
                        start_program("/apps/spaces.py", full(name))
                else:
                    open_item(name, action != "Open")
    except OSError as e:
        problem(action, e)
        fill()


w = Window("Files", width=640, height=420, x=170, y=70)
x = 8
for name in BUTTONS:
    w.add("button", name, x=x, y=8, width=len(name) * 8 + 14)
    x += len(name) * 8 + 18
w.add("field", "path", "/", x=132, y=40, width=-8)
w.add("list", "places", x=8, y=40, width=118, height=-32, icons="yes")
w.add("list", "list", x=132, y=72, width=-8, height=-32, icons="yes", multiple="yes", columns="0 -88 -148",
      header="Name|Size|Changed", menu="|".join(MENU))
w.add("text", "status", x=10, y=-24, width=-24, height=16, color="grey")
w.set(focus="list")
first = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "/home"
go(first if os.path.isdir(first) else "/")
KEYS = {2: "Days back", 3: "Copy", 24: "Cut", 22: "Paste", 1: "Select all", 8: "Up", 14: "New folder", 18: "Rename", planpi.DELETE: "Delete"}
seen = planpi.changes(folder)
for event in w.events(every=1):
    if event.kind == "click":
        do(event.name)
    elif event.kind == "menu":
        do(MENU[event.values[0]])
    elif event.kind == "key":
        if event.values[0] in KEYS:
            do(KEYS[event.values[0]])
    elif event.kind == "open" and event.name == "list" and event.values[0] < len(names):
        name = names[event.values[0]]
        try:
            do("Up") if name == ".." else open_item(name)
        except OSError as e:
            problem("Open", e)
            fill()
    elif event.kind == "select" and event.name == "places" and event.values[0] < len(places):
        go(places[event.values[0]])
    elif event.kind == "select":
        status()
    elif event.kind == "head":
        backwards = sort_by == event.values[0] and not backwards
        sort_by = event.values[0]
        fill()
    elif event.kind == "enter":
        path = os.path.normpath(os.path.join(folder, w["path"].text.strip()))
        if os.path.isdir(path):
            go(path)
        elif os.path.exists(path):
            go(os.path.dirname(path), [os.path.basename(path)])
        else:
            status("There is no " + path)
    if planpi.changes(folder) != seen and event.kind == "tick":
        fill()                          # somebody else changed something
        seen = planpi.changes(folder)
