"""Machines: other computers with Plan Π. Their programs can have windows here, and those of this one there. It changes the files in /machines."""
import os

import notice
import planpi
import machine_files as machines
import moving
from window import Window, dialog

w = Window("Machines", width=620, height=462, resizable="no", x=180, y=70)
w.add("text", "state", x=16, y=17, width=460, height=16)
w.add("button", "switch", x=-126, y=10, width=110, height=30)
w.add("text", "t1", "Other computers with Plan Π; nobody else can connect", x=16, y=52, color="blue")
w.add("list", "machines", x=16, y=74, width=-16, height=132, columns="110 170 150 0", header="Name|Address|Its windows here|Our windows there")
w.add("button", "add", "Add a machine", x=16, y=214, width=130, height=28)
w.add("button", "change", "Change", x=154, y=214, width=80, height=28)
w.add("button", "remove", "Remove", x=242, y=214, width=80, height=28)
w.add("button", "run", "Run a program there", x=-196, y=214, width=180, height=28)
w.add("button", "start", "Run a program from there", x=-216, y=248, width=200, height=28)
w.add("button", "move", "Move a running program there", x=16, y=248, width=240, height=28)
w.add("text", "t2", "What happened", x=16, y=290, color="blue")
w.add("list", "log", x=16, y=312, width=-16, height=74)
w.add("text", "note", "", x=16, y=396, width=-16, height=32, color="grey")
w.add("text", "notice", notice.REMOTE.replace("\n", " "), x=16, y=436, width=-16, height=16, color="red")
w.set(focus="machines")
names = []


def put(part, text):
    if w[part].text != text:
        w[part].text = text


def show():
    global names
    on = machines.running()
    names = machines.names()
    put("state", "Connections are on" if on else "Connections are off: nobody can connect, and no program has windows elsewhere")
    w["state"].set(color="green" if on else "grey")
    put("switch", "Turn off" if on else "Turn on")
    lines = []
    for m in map(machines.load, names):
        lines.append(f"{m.name}\t{m.address}{'' if m.port == machines.PORT else f':{m.port}'}\t{'allowed' if m.here else 'no'}\t{machines.state(m.name) if m.there else 'no'}")
    put("machines", "\n".join(lines))
    try:
        with open(machines.LOG) as f:
            last = f.read()[-3000:].rstrip("\n").split("\n")[-20:]
    except OSError:
        last = []
    put("log", "\n".join(reversed(last)))


def note(text, color="grey"):
    put("note", text)
    w["note"].set(color=color)


def chosen():
    at = w["machines"].get("selected", "")
    if at.isdigit() and int(at) < len(names):
        return names[int(at)]
    if len(names) == 1:
        return names[0]
    note("Select a machine first." if names else "There is no machine yet: \"Add a machine\".")
    return None


def edit(name=None):
    """Asks for a machine: a new one, or changes to this one."""
    m = machines.load(name) if name else machines.Machine("", "10.0.2.2")
    here, there, starts, stats, moves = m.here, m.there, m.starts, m.stats, m.moves
    p = Window(name or "A machine", width=500, height=446, resizable="no", place="center")
    p.add("text", "t1", "Name", x=16, y=14, color="blue")
    if name:
        p.add("text", "name", name, x=16, y=39)
    else:
        p.add("field", "name", "", x=16, y=34, width=140, height=26)
    p.add("text", "t2", "Address", x=172, y=14, color="blue")
    p.add("field", "address", m.address, x=172, y=34, width=190, height=26)
    p.add("text", "t3", "Port", x=378, y=14, color="blue")
    p.add("field", "port", str(m.port), x=378, y=34, width=106, height=26)
    p.add("text", "t4", "Such as 192.168.1.20. 10.0.2.2 is the computer that Plan Π runs on.", x=16, y=68, width=-16, height=32, color="grey")
    p.add("text", "t5", "The key: both machines need the same one", x=16, y=106, color="blue")
    p.add("field", "key", m.key, x=16, y=126, width=350, height=26)
    p.add("button", "new", "New key", x=-116, y=125, width=100, height=28)
    p.add("text", "t6", "Make it on one machine and type it on the other. Tell it to nobody else.", x=16, y=160, width=-16, height=32, color="grey")
    p.add("button", "here", "", x=16, y=206, width=468, height=30)
    p.add("button", "there", "", x=16, y=244, width=468, height=30)
    p.add("button", "starts", "", x=16, y=282, width=468, height=30)
    p.add("button", "stats", "", x=16, y=320, width=468, height=30)
    p.add("button", "moves", "", x=16, y=358, width=468, height=30)
    p.add("button", "ok", "Save", x=-200, y=404, width=88, height=28)
    p.add("button", "cancel", "Cancel", x=-104, y=404, width=88, height=28)
    p.set(focus="address" if name else "name")

    def labels():
        p["here"].text = "Its programs may have windows here: " + ("yes" if here else "no")
        p["there"].text = "Programs of this machine can have windows there: " + ("yes" if there else "no")
        short = ", ".join(title(s) for s in starts)
        p["starts"].text = "Programs it may start on this machine: " + ("none" if not starts else short if len(short) < 20 else f"{len(starts)} programs")
        p["stats"].text = "It may see what this machine is doing (stats): " + ("yes" if stats else "no")
        p["moves"].text = "Programs that run there may move to this machine: " + ("yes" if moves else "no")
    labels()
    try:
        for event in p.events():
            if event.kind == "key" and event.values[0] == 27 or event.kind == "click" and event.name == "cancel":
                return
            if event.kind == "click" and event.name in ("here", "there"):
                if event.name == "here":
                    here = not here
                else:
                    there = not there
                    starts = starts if there else []
                labels()
            elif event.kind == "click" and event.name == "stats":
                stats = not stats
                labels()
            elif event.kind == "click" and event.name == "moves":
                moves = not moves
                labels()
            elif event.kind == "click" and event.name == "starts":
                starts = choose(name or p["name"].text.strip() or "it", starts)
                there = there or bool(starts)       # their windows are there
                labels()
            elif event.kind == "click" and event.name == "new":
                p["key"].text = machines.new_key()
            elif event.kind == "enter" or event.kind == "click" and event.name == "ok":
                try:
                    new = machines.good_name(name or p["name"].text)
                    if not name and new in machines.names():
                        raise ValueError("there is a machine with this name already")
                    port = p["port"].text.strip()
                    if not port.isdigit():
                        raise ValueError("a port is a number, such as 5640")
                    machines.save(machines.Machine(new, p["address"].text.strip(), int(port), p["key"].text.strip(), here, there, starts, stats, moves))
                except ValueError as e:
                    dialog("Machines", wrapped(str(e)))
                    continue
                if not machines.running():
                    note("Saved. \"Turn on\" makes the connections.")
                elif there:
                    note(f"Saved. Programs in the space {machines.space_name(new)} have their windows on {new}.")
                return
    finally:
        p.close()


def title(path):
    return path.rpartition("/")[2][:-3].replace("_", " ").capitalize()


def choose(name, starts):
    """Which programs of this machine it may start; those in /bin only if they were allowed with "machine allow"."""
    among = sorted({f"/apps/{f}" for f in os.listdir("/apps") if machines.startable(f"/apps/{f}")} | set(starts), key=title)
    chosen = set(starts)
    p = Window("Programs", width=420, height=390, resizable="no", place="center")
    p.add("text", "t1", f"What {name} may start on this machine", x=16, y=14, color="blue")
    p.add("list", "programs", x=16, y=36, width=-16, height=200, columns="200 0", header="Program|Allowed", selected=0)
    p.add("text", "t2", f"The windows open on {name}. The programs run here with limits: no network, and of the files they see only {machines.SHARED}/{name}, as /home/documents.",
          x=16, y=246, width=-16, height=64, color="grey")
    p.add("button", "change", "Allow or not", x=16, y=346, width=130, height=28)
    p.add("button", "ok", "OK", x=-200, y=346, width=88, height=28)
    p.add("button", "cancel", "Cancel", x=-104, y=346, width=88, height=28)
    p.set(focus="programs")

    def fill():
        p["programs"].text = "\n".join(f"{title(path)}\t{'yes' if path in chosen else 'no'}" for path in among)
    fill()
    try:
        for event in p.events():
            if event.kind == "key" and event.values[0] == 27 or event.kind == "click" and event.name == "cancel":
                break
            if event.kind == "click" and event.name == "ok":
                return sorted(chosen)
            if event.kind == "open" or event.kind == "click" and event.name == "change":
                at = p["programs"].get("selected", "")
                if at.isdigit() and int(at) < len(among):
                    chosen ^= {among[int(at)]}
                    fill()
        return starts
    finally:
        p.close()


def start(name):
    """Has the other machine start a program."""
    among = machines.apps(name)
    if not among:
        return note(wrapped(machines.why_none(name)).replace("\n", " "), "red")
    p = Window(f"Run from {name}", width=360, height=300, resizable="no", place="center")
    p.add("text", "t1", f"Runs on {name}, with its window here", x=16, y=14, color="blue")
    p.add("list", "programs", "\n".join(map(title, among)), x=16, y=36, width=-16, height=206, selected=0)
    p.add("button", "ok", "Run", x=-200, y=258, width=88, height=28)
    p.add("button", "cancel", "Cancel", x=-104, y=258, width=88, height=28)
    p.set(focus="programs")
    path = None
    try:
        for event in p.events():
            if event.kind == "key" and event.values[0] == 27 or event.kind == "click" and event.name == "cancel":
                return
            if event.kind == "open" or event.kind == "click" and event.name == "ok":
                at = p["programs"].get("selected", "")
                if at.isdigit() and int(at) < len(among):
                    path = among[int(at)]
                    break
    finally:
        p.close()
    if path:
        note(f"{name} is asked for it...")
        try:
            machines.ask(name, path)
            note(f"{title(path)} runs on {name}. It saves in {machines.SHARED}/ there: its /home/documents.")
        except ValueError as e:
            note(wrapped(str(e)).replace("\n", " "), "red")


def move(name):
    """A program that runs here goes on there."""
    wrong = moving.why_not(name)
    if wrong:
        return note(wrapped(wrong).replace("\n", " "), "red")
    among = [p for p in moving.programs() if "Machines" not in p[2]]
    if not among:
        return note("No program is running that could be moved.")
    p = Window(f"Move to {name}", width=440, height=372, resizable="no", place="center")
    p.add("text", "t1", f"Goes on on {name}, as it is now", x=16, y=14, color="blue")
    p.add("list", "programs", "\n".join(", ".join(titles) for _, _, titles in among), x=16, y=36, width=-16, height=170, selected=0)
    p.add("button", "files", "", x=16, y=216, width=408, height=30)
    p.add("text", "t2", f"There it can use only its windows and the copies of its files, in {machines.SHARED}/. Connections to the network stay behind.", x=16, y=256, width=-16, height=48, color="grey")
    p.add("button", "move", "Move", x=-296, y=328, width=88, height=28)
    p.add("button", "copy", "Copy", x=-200, y=328, width=88, height=28)
    p.add("button", "cancel", "Cancel", x=-104, y=328, width=88, height=28)
    p.set(focus="programs")
    files, chosen = True, None
    try:
        p["files"].text = "Copies of the files in /home that it has used: yes"
        for event in p.events():
            if event.kind == "key" and event.values[0] == 27 or event.kind == "click" and event.name == "cancel":
                return
            if event.kind == "click" and event.name == "files":
                files = not files
                p["files"].text = "Copies of the files in /home that it has used: " + ("yes" if files else "no")
            elif event.kind == "open" or event.kind == "click" and event.name in ("move", "copy"):
                at = p["programs"].get("selected", "")
                if at.isdigit() and int(at) < len(among):
                    chosen = among[int(at)][0], event.kind == "click" and event.name == "copy", ", ".join(among[int(at)][2])
                    break
    finally:
        p.close()
    if chosen:
        pid, copy, titles = chosen
        note(f"{titles} is sent to {name}...")
        try:
            left = moving.send(name, pid, copy, files)
            note(f"{titles} goes on on {name}" + (", and here." if copy else ".") + (" Too large to come along: " + ", ".join(left) if left else ""))
        except ValueError as e:
            note(wrapped(str(e)).replace("\n", " "), "red")


def wrapped(text):
    """A sentence in lines that fit into a dialog."""
    text = text[:1].upper() + text[1:] + "."
    lines = [""]
    for word in text.split(" "):
        if len(lines[-1]) + len(word) > 60:
            lines.append("")
        lines[-1] = (lines[-1] + " " + word).strip()
    return "\n".join(lines)


def run(name):
    if not machines.load(name).there:
        return note(f"Programs of this machine may not have windows on {name}. \"Change\" allows it.")
    if not machines.connected(name):
        return note(f"{name} is {machines.state(name)}." + ("" if machines.running() else " \"Turn on\" makes the connections."), "red")
    planpi.spawn("/apps/spaces.py", "--in", machines.make_space(name))


show()
if not names:
    note("Two computers with Plan Π need each other's address and the same key. README.md says how to try it with two windows of QEMU.")
for event in w.events(every=2):
    kind, name = event.kind, event.name
    try:
        if kind == "click" and name == "switch":
            w["switch"].text = "..."
            if machines.running():
                machines.stop()
            else:
                machines.start()
        elif kind == "click" and name == "add":
            edit()
        elif kind == "open" and name == "machines" and event.values[0] < len(names):
            edit(names[event.values[0]])
        elif kind == "click" and name in ("change", "remove", "run", "start", "move"):
            machine = chosen()
            if machine and name == "change":
                edit(machine)
            elif machine and name == "run":
                run(machine)
            elif machine and name == "move":
                move(machine)
            elif machine and name == "start":
                start(machine)
            elif machine and dialog("Machines", f"Remove {machine}? Then it can't connect any more.", ("Remove", "Cancel")) == "Remove":
                machines.remove(machine)
    except OSError as e:
        dialog("Machines", f"This could not be done: {e}")
    show()
