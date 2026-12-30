"""Spaces: makes folders mean something else to a program, and starts programs there.

spaces.py [program]     to choose a space for this program
spaces.py --in SPACE    to choose a program for this space"""
import os
import sys

import planpi
import machine_files as machines
import space_files as spaces
from space_files import CHANGE, HIDDEN, READ
from window import Window, dialog

at_once = sys.argv[2] if sys.argv[1:2] == ["--in"] and len(sys.argv) == 3 else None
program = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 and not at_once else None
HOW = {CHANGE: "can change it", READ: "can only read", HIDDEN: "doesn't see it"}
OTHERS = {CHANGE: "is as usual", READ: "can only be read", HIDDEN: "is hidden"}
LIMITS = {None: "are not limited", spaces.NO_NETWORK: "limited, no network", spaces.INTERNET: "limited, internet", spaces.NETWORK: "limited, network"}
names, now, space = [], None, None              # the spaces, the name of the chosen one, and what it says


def pick(title, folder, programs=False):
    """Lets the user look for a folder, or a program. Returns its path, or None."""
    while not os.path.isdir(folder):
        folder = os.path.dirname(folder)
    p = Window(title, width=380, height=360, resizable="no", place="center")
    p.add("text", "path", folder, x=12, y=12, width=-12, height=16, color="blue")
    p.add("list", "list", x=12, y=34, width=-12, height=276, icons="yes")
    p.add("button", "cancel", "Cancel", x=-92, y=322, width=80, height=28)
    p.add("button", "ok", "Run" if programs else "Use this folder", x=-240, y=322, width=140, height=28)
    p.set(focus="list")

    def fill():
        found = [".."] if folder != "/" else []
        try:
            inside = sorted((n for n in os.listdir(folder) if n[0] != "."), key=lambda n: n.lower())
        except OSError:
            inside = []
        folders = [n for n in inside if os.path.isdir(os.path.join(folder, n))]
        files = [n for n in inside if programs and n.endswith(".py") and n not in folders]
        found += folders + files
        p["path"].text = folder
        p["list"].text = "\n".join(("up" if n == ".." else "program" if n in files else "folder") + "\t" + n for n in found)
        p["list"].set(selected="0" if found else "")
        return found, files

    found, files = fill()
    try:
        for event in p.events():
            if event.kind == "key" and event.values[0] == 27 or event.kind == "click" and event.name == "cancel":
                return None
            if event.kind == "open" and event.values[0] < len(found):
                chosen = found[event.values[0]]
                if chosen in files:
                    return os.path.join(folder, chosen)
                folder = os.path.normpath(os.path.join(folder, chosen))
                found, files = fill()
            elif event.kind == "click" and event.name == "ok":
                at = p["list"].get("selected", "")
                chosen = found[int(at)] if at.isdigit() and int(at) < len(found) else ""
                if programs:
                    if chosen in files:
                        return os.path.join(folder, chosen)
                else:                           # the selected folder, or with ".." or nothing, the one that is open
                    return folder if chosen in ("", "..") else os.path.join(folder, chosen)
    finally:
        p.close()


if at_once:                                     # only the question which program
    at = pick(f"Run in {at_once}", "/apps", True)
    if at:
        planpi.spawn(at, space=at_once)
    sys.exit()

w = Window("Spaces", width=680, height=400, resizable="no", x=150, y=80)
w.add("text", "t1", "Spaces", x=16, y=14, color="blue")
w.add("list", "names", x=16, y=36, width=160, height=276)
w.add("button", "new", "New", x=16, y=320, width=76, height=28)
w.add("button", "delete", "Delete", x=100, y=320, width=76, height=28)
w.add("text", "t2", "What a program sees there", x=192, y=14, color="blue")
w.add("list", "places", x=192, y=36, width=-16, height=276, columns="160 170 0", header="The program sees|It really is|The program")
w.add("button", "add", "Add a folder", x=192, y=320, width=120, height=28)
w.add("button", "change", "Change", x=320, y=320, width=80, height=28)
w.add("button", "remove", "Remove", x=408, y=320, width=80, height=28)
w.add("button", "run", "Run a program in it" if program is None else f"Run {os.path.basename(program)[:22]} in it", x=-256, y=360, width=240, height=30)
w.add("text", "note", "", x=16, y=360, width=390, height=32, color="grey")
w.set(focus="names")


def number(event_or_part, among):
    chosen = w[event_or_part].get("selected", "").split(" ")[0]
    return int(chosen) if chosen.isdigit() and int(chosen) < len(among) else None


def note(text, color="grey"):
    w["note"].text = text
    w["note"].set(color=color)


def show(name=None):
    """Lists the spaces, and what is in the one with this name."""
    global names, now, space
    names = spaces.names()
    now = name if name in names else names[0] if names else None
    w["names"].text = "\n".join(names)
    w["names"].set(selected=names.index(now) if now else "")
    space = None
    if now is None:
        w["places"].text = ""
        return note("A space gives a program its own view of the files. \"New\" makes one.")
    try:
        space = spaces.load(now)
    except (ValueError, OSError) as e:
        w["places"].text = ""
        return note(str(e), "red")
    show_places()


def show_places(selected=None):
    lines = [f"{path}\t{real or ''}\t{HOW[how]}" for path, real, how in space.places]
    w["places"].text = "\n".join(lines + [f"everything else\t\t{HOW[space.others]}", f"Programs\t{LIMITS[space.limits]}\t"])
    row = next((i for i, p in enumerate(space.places) if p[0] == selected), None)
    w["places"].set(selected="" if row is None else row)
    gone = [p[1] for p in space.places if p[2] != HIDDEN and not os.path.exists(p[1])]
    without = [p[0] for p in spaces.NEEDED if space.others == HIDDEN and not any(q[0] == p[0] and q[2] != HIDDEN for q in space.places)]
    far = machines.missing(now)
    if far:
        note(f"Windows go to {far}, but there is no connection: {machines.state(far)}.", "red")
    elif gone and not gone[0].startswith("/far/"):
        note(f"There is no {gone[0]} now, so programs don't see it.", "red")
    elif without:
        note(f"Programs with windows need {' and '.join(without)}.", "red")
    else:
        note("Everything else " + OTHERS[space.others] + ".\nPrograms that run already don't notice changes.")


def edit(place=None):
    """Asks for a place in the space: a new one, or changes to this one."""
    name, real, how = place or ("", "", CHANGE)
    p = Window("A folder of the space", width=460, height=214, resizable="no", place="center")
    p.add("text", "t1", "It really is (a folder or a file)", x=16, y=14, color="blue")
    p.add("field", "real", real or "", x=16, y=34, width=310, height=26)
    p.add("button", "look", "Look for it", x=-126, y=33, width=110, height=28)
    p.add("text", "t2", "The program sees it as", x=16, y=72, color="blue")
    p.add("field", "name", name, x=16, y=92, width=310, height=26)
    p.add("text", "t3", "The program", x=16, y=137, color="blue")
    p.add("button", "how", HOW[how], x=116, y=130, width=150, height=28)
    p.add("button", "ok", "OK", x=-200, y=176, width=88, height=28)
    p.add("button", "cancel", "Cancel", x=-104, y=176, width=88, height=28)
    p.set(focus="real")
    try:
        for event in p.events():
            if event.kind == "key" and event.values[0] == 27 or event.kind == "click" and event.name == "cancel":
                return
            if event.kind == "click" and event.name == "how":
                how = {CHANGE: READ, READ: HIDDEN, HIDDEN: CHANGE}[how]
                p["how"].text = HOW[how]
            elif event.kind == "click" and event.name == "look":
                found = pick("Choose a folder", p["real"].text.strip() or "/home")
                if found:
                    p["real"].text = found
                    if not p["name"].text.strip() and found != "/":
                        p["name"].text = "/" + os.path.basename(found)
            elif event.kind == "enter" or event.kind == "click" and event.name == "ok":
                try:
                    name = p["name"].text.strip() or p["real"].text.strip()
                    space.put(name, p["real"].text, how, place and place[0])
                except ValueError as e:
                    dialog("Spaces", str(e)[:1].upper() + str(e)[1:] + ".")
                    continue
                spaces.save(now, space)
                show_places(spaces.good_path(name))
                return
    finally:
        p.close()


def new():
    text = "Name of the new space:"
    name = ""
    while True:
        name = dialog("New space", text, ("OK", "Cancel"), name)
        if name is None:
            return
        try:
            name = spaces.good_name(name)
        except ValueError as e:
            text = str(e)[:1].upper() + str(e)[1:] + "."
            continue
        if name not in spaces.names():
            break
        text = "There is a space with this name already."
    spaces.save(name, spaces.Space())
    show(name)


def change_others():
    """Changes what happens to everything that isn't listed."""
    if space.limits:
        return note("With limits, everything else is always hidden.")
    answer = dialog("Spaces", "Everything that is not in the list:", ("As usual", "Only read", "Hidden", "Cancel"))
    if answer == "Hidden":
        space.hide_others()
    elif answer == "Only read":
        space.others = READ
        if not any(p[0] == "/windows" for p in space.places):
            space.put("/windows", "/windows", CHANGE)       # or its windows couldn't be there
    elif answer == "As usual":
        space.others = CHANGE
    else:
        return
    spaces.save(now, space)
    show_places()


def change_limits():
    """What programs may do besides using files."""
    answers = {"No limits": None, "No network": spaces.NO_NETWORK, "Internet": spaces.INTERNET, "All network": spaces.NETWORK}
    answer = dialog("Limits", "With limits, programs see nothing but the folders in the list,\nand can't use other programs or their windows. The network:", (*answers, "Cancel"))
    if answer in answers:
        space.limit(answers[answer])
        spaces.save(now, space)
        show_places()


def chosen_place():
    """A place, None if nothing is selected, "others" or "limits"."""
    lines = space.places + ["others", "limits"]
    row = number("places", lines)
    return None if row is None else lines[row]


def change():
    place = chosen_place()
    if place is None:
        note("Select a line first.")
    elif place == "others":
        change_others()
    elif place == "limits":
        change_limits()
    else:
        edit(place)


def run():
    path = program or pick(f"Run in {now}", "/apps", True)
    far = machines.missing(now)
    if path and far:
        note(f"There is no connection to {far}, where its windows would be: {machines.state(far)}.", "red")
    elif path:
        planpi.spawn(path, space=now)
        note(f"{os.path.basename(path)} was started in {now}.")


show()
if planpi.space():
    note(f"This window is in the space {planpi.space()} itself: it can't start programs in another.", "red")
for event in w.events():
    kind, name = event.kind, event.name
    try:
        if kind == "select" and name == "names" and event.values[0] < len(names):
            if names[event.values[0]] != now:
                show(names[event.values[0]])
        elif kind == "click" and name == "new":
            new()
        elif now is None or not (kind == "click" or kind == "open"):
            pass
        elif name == "delete":
            if dialog("Spaces", f"Delete the space {now}? The files that it shows stay.", ("Delete", "Cancel")) == "Delete":
                os.remove(f"{spaces.ROOT}/{now}")
                show()
        elif space is None:
            note(f"/home/spaces/{now} has a mistake. Open it with Files to repair it.", "red")
        elif kind == "open" and name == "places" or name == "change":
            change()
        elif name == "add":
            edit()
        elif name == "remove":
            place = chosen_place()
            if place in (None, "others", "limits"):
                note("Select a folder first." if place is None else "This line always stays; \"Change\" changes it.")
            else:
                space.remove(place[0])
                spaces.save(now, space)
                show_places()
        elif name == "run":
            run()
    except PermissionError:
        dialog("Spaces", "This is not allowed here.")
        show(now)
    except (OSError, ValueError) as e:
        dialog("Spaces", f"This could not be done: {e}")
        show(now)
