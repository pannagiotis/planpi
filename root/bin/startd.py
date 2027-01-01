"""startd: starts programs that other machines ask for. "machine on" starts it, if a machine may start any.

linkd, which talks to the other machines, can't start programs: it is limited, and only writes down what NAME asks for
in /far/NAME/asked. This program looks whether /machines/NAME allows it ("may start"), and starts it in the space
/home/spaces/from-NAME: that has limits, shows its windows on that machine, and /home/documents there is /home/shared/NAME here.
It also makes programs of what linkd has put into /far/NAME/arriving: they were running on that machine, and go on here, in
the space /home/spaces/moved-NAME, if "may move here" is in /machines/NAME. See lib/moving.py.

Such a program can ask for another one
(lib/starting.py), which is started in the same way. Nothing else of this machine can be seen. Without a connection the programs are stopped after 2 minutes, and at once
when they aren't allowed any more."""
import os
import re
import select
import sys
import time

import planpi
import ujson
import machine_files as machines
import moving
import settings
from machine_files import FAR, ROOT, log

WAIT = 120                                          # seconds without a connection
MOST = 6                                            # programs that one machine can have running


def now():
    return time.ticks_ms() // 1000


class Machine:
    def __init__(self, name):
        self.name = name
        self.asked = f"{FAR}/{name}/asked"
        self.requests = f"{FAR}/{name}/requests"    # its programs ask here
        self.watches = planpi.Watch(self.asked), planpi.Watch(self.requests + "/asked"), planpi.Watch(f"{FAR}/{name}/arrived")
        self.times = []                             # of the last starts
        self.pids = {}                              # pid: the program
        self.lost = None                            # since when there is no connection

    def look(self, known):
        """What was asked, and whether what runs may go on. known: the machine as its file is now, or None."""
        for watch in self.watches:
            watch.look()
        may = known.starts if known and known.there else []
        for pid, path in list(self.pids.items()):
            if not planpi.running(pid):
                del self.pids[pid]
            elif path not in may:
                self.stop(pid, "isn't allowed any more")
        if self.pids and not machines.connected(self.name):
            self.lost = now() if self.lost is None else self.lost
            if now() - self.lost > WAIT:
                for pid in list(self.pids):
                    self.stop(pid, "the connection was lost")
        else:
            self.lost = None
        if planpi.changes(self.asked):
            for line in (planpi.take(self.asked) or "").split("\n")[:20]:
                m = re.match(r"([0-9a-f]{8}) (/.*)$", line)
                if m:
                    wrong = self.start(m.group(2), may)
                    try:
                        planpi.append(f"{FAR}/{self.name}/started", f"{m.group(1)} {wrong}\n")
                    except OSError:
                        pass                        # it is gone again

        self.inside(may)
        self.arrivals(known)

    def arrivals(self, known):
        """Programs that go on here."""
        far = f"{FAR}/{self.name}"
        if not planpi.changes(far + "/arrived"):
            return
        for line in (planpi.take(far + "/arrived") or "").split("\n")[:5]:
            m = re.match(r"([0-9a-f]{8}) go$", line)
            if not m:
                continue
            file, wrong = f"{far}/arriving/{m.group(1)}", ""
            try:
                if not known or not known.moves:
                    raise ValueError("programs may not be moved there")
                pid = moving.make(file, self.name)
                log(f"{self.name}: a program has moved here, and goes on as number {pid}")
            except (OSError, ValueError, MemoryError) as e:
                wrong = "there isn't enough memory" if isinstance(e, MemoryError) else str(e) or "it couldn't be made there"
                log(f"{self.name}: a program couldn't move here: {wrong}")
            for do in lambda: os.remove(file), lambda: planpi.append(far + "/settled", f"{m.group(1)} {wrong}\n"):
                try:
                    do()
                except OSError:
                    pass                            # the connection is gone again

    def inside(self, may):
        """What programs that run here for this machine want to start."""
        asked, answers = self.requests + "/asked", self.requests + "/answers"
        if not planpi.changes(asked):
            return
        try:
            lines = (planpi.take(asked) or "").split("\n")[:20]
        except (OSError, UnicodeError):
            return
        for line in lines:
            try:
                number, path, *args = ujson.loads(line)
                if not re.match(r"[0-9a-f]{8}$", number) or len(args) > 4 or not all(isinstance(a, str) and len(a) < 300 and "\0" not in a for a in [path] + args):
                    continue
            except (ValueError, TypeError):
                continue
            wrong = self.start(path, may, args)
            if path not in may:
                wrong = (f"{path.rpartition('/')[2][:40]} may not be started from {self.name}. It can be allowed on the machine that this program runs on: "
                         f"Machines, {self.name}, Change, \"Programs it may start\"")
            try:
                if planpi.changes(answers) and os.stat(answers).st_size > 4000:
                    os.remove(answers)
                planpi.append(answers, f"{number} {wrong}\n")
            except OSError:
                pass

    def start(self, path, may, args=()):
        """Returns what is wrong, or an empty text."""
        program = path.rpartition("/")[2]
        if path not in may:
            log(f"{self.name}: wanted to start {path[:100]}, which isn't allowed")
            return "that program isn't allowed there"
        self.times = [t for t in self.times if now() - t < 10]
        if len(self.times) >= 8:
            return "that was too fast: try again in a moment"
        if len(self.pids) >= MOST:
            return f"{MOST} programs of this machine are running there already"
        try:
            space = machines.guest_space(self.name)
            os.makedirs(self.requests, exist_ok=True)
            pid = planpi.spawn(path, *args, space=space)
        except (OSError, ValueError, MemoryError) as e:
            log(f"{self.name}: {program} couldn't be started: {e}")
            return "it couldn't be started there; /far/log on that machine says why"
        self.pids[pid] = path
        self.times.append(now())
        log(f"{self.name}: started {program}")
        return ""

    def stop(self, pid, why):
        log(f"{self.name}: {self.pids.pop(pid).rpartition('/')[2]} was stopped: {why}")
        planpi.kill(pid)


def main():
    among, files, seen = {}, {}, -1
    root = planpi.Watch(ROOT)
    while True:
        root.look()
        if planpi.changes(ROOT) != seen:
            seen = planpi.changes(ROOT)
            files = {name: machines.load(name) for name in machines.names()}
            for name, m in files.items():
                if (m.moves or m.starts and m.there) and name not in among:
                    among[name] = Machine(name)
        on = settings.load().get("machines") == "on"
        for name, m in list(among.items()):
            m.look(files.get(name) if on else None)
            if not m.pids and not (name in files and (files[name].moves or files[name].starts and files[name].there)):
                del among[name]
        if not on or not among:
            return
        poll = select.poll()
        for watch in [root] + [watch for m in among.values() for watch in m.watches]:
            poll.register(watch, select.POLLIN)
        poll.poll(2000)


if __name__ == "__main__":
    if "--help" in sys.argv:
        sys.exit(print(__doc__))
    if any(t[1] == "startd.py" and t[2] != "dead" and t[0] != planpi.getpid() for t in planpi.tasks()):
        sys.exit("startd: it is running already")
    main()
