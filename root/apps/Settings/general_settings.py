"""Changes the file /home/settings/general. Every change takes effect at once."""
import os

import planpi

import settings
from window import Window

LAYOUTS = "/lib/keyboards"
SWITCH = ("alt+shift", "Alt + Shift"), ("ctrl+shift", "Ctrl + Shift"), ("ctrl+space", "Ctrl + Space"), ("none", "only by mouse")
SCREENS = "800x600", "1024x768", "1152x864", "1280x720", "1280x800", "1280x1024", "1440x900", "1600x900", "1680x1050", "1912x1008", "1920x1080", "1920x1200"
STARTS = "rio", "desktop", "console"
ACCENTS = "#2F6FD0", "#2E9E50", "#8A50C0", "#C83C3C", "#C07020", "#50606E"


def title(name):
    try:
        with open(f"{LAYOUTS}/{name}") as f:
            return f.readline().strip("# \n") or name
    except OSError:
        return name


def show():
    """Brings the window up to date with the file."""
    now = settings.load()
    used = now.get("keyboard", "us").replace(",", " ").split()
    w["used"].text = "\n".join(f"{n}\t{titles.get(n, '(no such layout)')}" for n in used)
    index = [k for k, _ in SWITCH].index(now.get("switch", "alt+shift")) if now.get("switch", "alt+shift") in dict(SWITCH) else 0
    w["switch"].set(selected=index)
    size = now.get("screen", "1024x768").replace(" ", "")
    w["screen"].text = size.replace("x", " x ")
    w["clock"].text = "12 hours" if now.get("clock") == "12" else "24 hours"
    w["start"].text = now["start"] if now.get("start") in STARTS else "rio"
    w["look"].text = "rio, as in Plan 9" if now.get("environment") == "rio" else "the desktop"
    return now, used


def selected(part):
    n = w[part].get("selected", "")
    return int(n) if n.isdigit() else None


names = sorted(n for n in os.listdir(LAYOUTS) if n[0] != ".")
titles = {n: title(n) for n in names}
w = Window("General settings", width=560, height=400, resizable="no", x=220, y=44)
w.add("text", "t1", "Keyboard layouts", x=16, y=14, color="blue")
w.add("list", "all", "\n".join(f"{n}\t{titles[n]}" for n in names), x=16, y=36, width=210, height=150, columns="36 0")
w.add("button", "add", "Add >", x=236, y=56, width=84)
w.add("button", "remove", "< Remove", x=236, y=88, width=84)
w.add("button", "first", "Make first", x=236, y=120, width=84)
w.add("list", "used", x=330, y=36, width=214, height=74, columns="36 0")
w.add("text", "t2", "Change layout with", x=330, y=118)
w.add("list", "switch", "\n".join(text for _, text in SWITCH), x=330, y=138, width=214, height=78)
w.add("text", "t5", "Color of titles and buttons", x=16, y=232, color="blue")
for i, accent in enumerate(ACCENTS):
    w.add("button", f"accent {i}", " ", x=16 + i * 44, y=254, width=38, height=28, background=accent)
w.add("text", "t8", "Size of the screen", x=330, y=232, color="blue")
w.add("button", "screen", x=330, y=255, width=150, height=28, drop="|".join(s.replace("x", " x ") for s in SCREENS))
w.add("text", "t6", "Clock", x=16, y=310, color="blue")
w.add("button", "clock", x=70, y=305, width=96)
w.add("text", "t7", "Plan Π starts with", x=200, y=310, color="blue")
w.add("button", "start", x=348, y=305, width=112, drop="|".join(STARTS))
w.add("button", "file", "Edit the settings file", x=16, y=356)
w.add("text", "t9", "It is now", x=312, y=361, color="blue")
w.add("button", "look", x=400, y=356, width=144)
now, used = show()
seen = planpi.changes(settings.FILE)
for event in w.events(every=1):
    kind, name = event.kind, event.name
    if kind == "open" and name in ("all", "used"):
        kind, name = "click", "add" if name == "all" else "remove"
    if kind == "click":
        if name == "add" and selected("all") is not None:
            new = names[selected("all")]
            if new not in used and len(used) < 8:
                settings.change("keyboard", " ".join(used + [new]))
        elif name in ("remove", "first") and selected("used") is not None and selected("used") < len(used):
            one = used.pop(selected("used"))
            if name == "first":
                used.insert(0, one)
            settings.change("keyboard", " ".join(used or ["us"]))
            w["used"].set(selected=0)
        elif name.startswith("accent "):
            settings.change("accent", ACCENTS[int(name[7:])])
        elif name == "clock":
            settings.change("clock", "24" if now.get("clock") == "12" else "12")
        elif name == "look":
            settings.change("environment", "desktop" if now.get("environment") == "rio" else "rio")
        elif name == "file":
            planpi.spawn("/apps/editor.py", settings.FILE)
    elif kind == "select" and name == "switch":
        settings.change("switch", SWITCH[event.values[0]][0])
    elif kind == "menu" and name == "screen":
        settings.change("screen", SCREENS[event.values[0]])
    elif kind == "menu" and name == "start":
        settings.change("start", STARTS[event.values[0]])
    if planpi.changes(settings.FILE) != seen:
        seen = planpi.changes(settings.FILE)
        now, used = show()
