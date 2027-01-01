"""machine: other computers with Plan Π, whose programs can have their windows here, or show those of this one.

machine                              the machines, and how the connections are
machine on, machine off              makes connections, now and at every start of Plan Π; or stops it
machine key                          makes a new key: two machines need the same one
machine add NAME ADDRESS KEY here    programs of that machine may have windows on this one
machine add NAME ADDRESS KEY there   programs of this machine can have windows on that one; "both": in both directions
machine remove NAME
machine run NAME PROGRAM [ARG...]    runs a program here that has its windows there
machine start NAME                   which programs of that machine can be started from here
machine start NAME PROGRAM           starts one there, that has its windows here
machine allow NAME [PROGRAM...]      which programs that machine may start on this one, such as: allow bob editor paint;
                                     without programs: none. They see only /home/shared/NAME, as /home/documents
machine move NAME PROGRAM             a program that runs here goes on there, as it is now, and ends here. PROGRAM is its
                                     name, its number or the title of its window, such as: machine move bob blocks
machine copy NAME PROGRAM             the same, but it also goes on here. "-n" at the end of both: without copies of its files
machine moves NAME yes                whether programs of that machine may move to this one; or: no
machine stats NAME yes                whether that machine may see what this one is doing, in its window stats; or: no

ADDRESS is one such as 192.168.1.20, or 192.168.1.20:5641 if it isn't port 5640. 10.0.2.2 is the computer that runs
QEMU. Nobody else can connect. The others get windows, can't see files, and can start only what you allow."""
import os
import sys
import time

import planpi
import machine_files as machines
import moving


def show():
    print("Connections are", "on" if machines.running() else "off (machine on)")
    for name in machines.names():
        m = machines.load(name)
        print(f"{name:16} {m.address}" + (f", port {m.port}" if m.port != machines.PORT else "")
              + ("; its programs may have windows here" if m.here else "")
              + (f"; windows there: {machines.state(name)}" if m.there else "") + ("" if m.here or m.there else "; nothing is allowed")
              + ("; may start: " + ", ".join(p.rpartition("/")[2][:-3] for p in m.starts) if m.starts else "") + ("; may see the stats of this one" if m.stats else "") + ("; its programs may move here" if m.moves else ""))
    if not machines.names():
        print("There are no machines (machine add)")
    print("What happened:", machines.LOG)


def run(name, program, *args):
    path = program if program.endswith(".py") or "/" in program else f"/bin/{program}.py"
    if name not in machines.names() or not machines.load(name).there:
        sys.exit(f"machine: {name} is not a machine that shows windows of this one (machine)")
    if not os.path.isfile(path):
        sys.exit(f"machine: there is no program {program}")
    for _ in range(50):                             # it may have been turned on just now
        if machines.connected(name) or not machines.running():
            break
        time.sleep(0.1)
    if not machines.connected(name):
        sys.exit(f"machine: {name} is {machines.state(name)}" + ("" if machines.running() else " (machine on)"))
    sys.exit(planpi.run(path, *args, space=machines.make_space(name)))


args = sys.argv[1:]
try:
    if not args:
        show()
    elif args == ["on"]:
        machines.start()
        show()
    elif args == ["off"]:
        machines.stop()
    elif args == ["key"]:
        print(machines.new_key())
    elif args[0] == "add" and len(args) == 5 and args[4] in ("here", "there", "both"):
        address, _, port = args[2].partition(":")
        if port and not port.isdigit():
            raise ValueError("a port is a number, such as 5641")
        name = machines.good_name(args[1])
        old = machines.load(name)                   # nothing is allowed in one that isn't there
        machines.save(machines.Machine(name, address, int(port or machines.PORT), args[3],
                                       args[4] != "there", args[4] != "here", old.starts if args[4] != "here" else (), old.stats, old.moves))
    elif args[0] in ("move", "copy") and (len(args) == 3 or len(args) == 4 and args[3] == "-n"):
        pid = moving.find(args[2])
        for path in moving.send(args[1], pid, args[0] == "copy", len(args) == 3):
            print(f"{path} is too large, and stayed here")
        print(f"It goes on on {args[1]}." + (f" Copies of its files are there, in {machines.SHARED}/" if len(args) == 3 else ""))
    elif args[0] in ("stats", "moves") and len(args) == 3 and args[2] in ("yes", "no"):
        if args[1] not in machines.names():
            raise ValueError(f"there is no machine {args[1]}")
        m = machines.load(args[1])
        setattr(m, args[0], args[2] == "yes")
        machines.save(m)
    elif args[0] == "remove" and len(args) == 2:
        machines.remove(args[1])
    elif args[0] == "start" and len(args) in (2, 3) or args[0] == "allow" and len(args) > 1:
        if args[1] not in machines.names():
            raise ValueError(f"there is no machine {args[1]}")
        if args[0] == "allow":
            m = machines.load(args[1])
            m.starts = sorted(set(map(machines.find_program, args[2:])))
            machines.save(m)
        elif len(args) == 2:
            among = machines.apps(args[1])
            if not among:
                raise ValueError(machines.why_none(args[1]))
            print("\n".join(p.rpartition("/")[2][:-3] for p in among))
        else:
            among = [p for p in machines.apps(args[1]) or [] if args[2] in (p, p.rpartition("/")[2], p.rpartition("/")[2][:-3])]
            machines.ask(args[1], among[0] if among else args[2])
    elif args[0] == "run" and len(args) > 2:
        run(*args[1:])
    else:
        sys.exit(__doc__)
except (ValueError, OSError) as e:
    sys.exit(f"machine: {e}")
