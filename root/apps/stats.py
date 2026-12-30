"""stats: graphs of what the machine is doing, after the program of Plan 9.

    stats.py            the graphs of the last time
    stats.py -lme       load, memory and network; the letters are in GRAPHS
    stats.py -T 5       looks every 5 seconds
    stats.py bob        this machine and bob side by side; bob is one of /machines, and must allow it

The numbers come from /proc/stats, where the kernel only counts up: a graph shows how much was added since the last look.
Those of bob are in /far/bob/stats: /bin/linkd.py gets them again whenever something is written into /far/bob/look.
The right button adds graphs and machines and drops them; those shown are kept in /home/settings/stats."""
import os
import sys
import time

import _image
import planpi
import settings
from window import Window

FILE, KEPT = "/proc/stats", "/home/settings/stats"
HERE = "."                                      # this machine, among the names of others: none can be called that
HEAD = 20                                       # pixels at the top for the names of machines, if there are others
PATIENCE = 4000                                 # ms without news, until a machine counts as silent
LABELS = 84                                     # pixels at the left, for names and numbers
MOST = 2000                                     # samples that are kept: more than a screen is wide
COLORS = (("#FFAAAA", "#BB5D5D"), ("#AAFFFF", "#4C9999"), ("#FFFFAA", "#99994C"), ("#AAFFAA", "#448844"), ("#88EEDD", "#2E8474"), ("#D8EE88", "#7C9030"),
          ("#CCCCFF", "#6666BB"), ("#FFD5AA", "#B07A3C"), ("#F4BBEE", "#A0559A"))       # as many as GRAPHS

def since(new, old, name):                      # the kernel's numbers begin again at 0 after 2^32
    return (int(new[name]) - int(old[name])) % (1 << 32)


def share(new, old):                            # of the processor's time, in percent
    all = since(new, old, "cycles")
    return min(100, max(0, 100 - 100 * since(new, old, "idle") / all)) if all else 0


def rate(*names):
    return lambda new, old, seconds: sum(since(new, old, n) for n in names) / seconds


# letter: name, value, the least that the whole height means (None: all of the memory), what a value is
GRAPHS = {
    "u": ("cpu", lambda new, old, seconds: share(new, old), 100, "%"),
    "l": ("load", lambda new, old, seconds: max(0, float(new["load"]) - float(old["load"])) / seconds, 1, ""),
    "m": ("mem", lambda new, old, seconds: max(0, int(new["memory"]) - int(new["free"])), None, "B"),
    "e": ("ether", rate("bytes in", "bytes out"), 1000, "B/s"),
    "r": ("etherin", rate("bytes in"), 1000, "B/s"),
    "t": ("etherout", rate("bytes out"), 1000, "B/s"),
    "c": ("context", rate("switches"), 100, "/s"),
    "i": ("intr", rate("interrupts"), 100, "/s"),
    "s": ("syscall", rate("calls"), 100, "/s"),
}
USUAL = "ulmecs"


NEEDED = "time", "cycles", "idle", "load", "memory", "free", "switches", "interrupts", "calls", "bytes in", "bytes out"


def machines():
    """The names of the others; their files are read only by who needs more."""
    try:
        return sorted(n for n in os.listdir("/machines") if n[0] != ".")
    except OSError:
        return []


class Source:
    """A machine, and what was seen of it. None among the samples: nothing was known then."""

    def __init__(self, name):
        self.name = name
        self.samples = {k: [] for k in GRAPHS}  # all are kept, also of those not shown: a graph that is added has a past
        self.last, self.news, self.why, self.memory = None, time.ticks_ms(), "", 1
        self.sample(first=True)

    def look(self):
        """The numbers, or None; then self.why says why."""
        folder = "/far/" + self.name
        try:
            if self.name != HERE:
                planpi.replace(folder + "/look", None, "")          # what comes of that is there the next time
            with open(FILE if self.name == HERE else folder + "/stats") as f:
                numbers = dict(line.split(": ", 1) for line in f.read().split("\n") if line)
        except (OSError, ValueError):
            import machine_files
            state = machine_files.state(self.name) if self.name in machine_files.names() else "removed"
            self.why = {"off": "connections are off", "connected": "no answer"}.get(state, "not connected" if "not connected" in state else state)
            return None
        self.why = numbers.get("wrong", "") or ("" if all(n in numbers for n in NEEDED) else "it says something else")
        return None if self.why else numbers

    def sample(self, first=False):
        new, old = self.look(), self.last
        values = {}
        if new:
            seconds = float(new["time"]) - float(old["time"]) if old else 0
            if seconds > 0:
                values = {k: g[1](new, old, seconds) for k, g in GRAPHS.items()}
            if old is None or seconds:          # less than 0: it has been started again
                self.last, self.news, self.memory = new, time.ticks_ms(), max(1, int(new["memory"]))
            elif time.ticks_diff(time.ticks_ms(), self.news) < PATIENCE:
                values = {k: all[-1] for k, all in self.samples.items() if all}        # nothing new yet
            else:
                self.why = "silent"
        else:
            self.last = None
        if not first:
            for k, all in self.samples.items():
                all.append(values.get(k))
                if len(all) > MOST:
                    del all[:MOST // 4]


def scale(most, least):
    """1, 2 or 5 and zeros: the first that is enough."""
    while least < most:
        least = least * 5 // 2 if str(least)[0] == "2" else least * 2
    return least


def short(n, unit):
    for sign in ("", "K", "M"):
        if n < 999.5 or sign == "M":
            break
        n /= 1000
    return ("%.1f" % n if n < 9.95 and (sign or not unit) else "%d" % (n + 0.5)) + (" " if sign or unit[:1] == "B" else "") + sign + unit


class Stats:
    def __init__(self, shown, names, every):
        self.shown, self.every = shown, every
        self.sources = [Source(n) for n in names]
        self.at, self.drawn = time.ticks_ms(), 0
        self.w = Window("stats", width=LABELS + max(240, min(180 * len(names), 900)), height=60 * len(shown) + (HEAD if self.headed() else 0), background="white")
        self.graphs = self.w.add("drawing", "graphs", x=0, y=0, width=0, height=0)
        self.choices = None
        self.menu()
        self.draw()

    def headed(self):
        return len(self.sources) > 1 or self.sources[0].name != HERE

    def menu(self):
        """What the right button offers: (label, graph, machine) for each line."""
        names = [s.name for s in self.sources]
        choices = [(("drop " if k in self.shown else "add ") + g[0], k, None) for k, g in GRAPHS.items()]
        others = sorted(set(machines()) | set(names) - {HERE})
        if others:
            choices += [(("drop " if n in names else "add ") + ("this machine" if n == HERE else n), None, n) for n in [HERE] + others]
        if choices != self.choices:
            self.choices = choices
            self.graphs.set(menu="|".join(c[0] for c in choices))

    def draw(self):
        """Names and numbers are text over one picture with all graphs, as nearly all of that changes each time."""
        width, height = self.w.size()
        head, count, one = HEAD if self.headed() else 0, len(self.sources), not self.headed()
        room, tall_all = max(10 * count, width - LABELS), max(len(self.shown), height - head)
        columns = [(room * c // count, room * (c + 1) // count - (2 if c < count - 1 else 0)) for c in range(count)]
        text, shapes = [], []
        if head:
            text.append(f"fill 0 0 {width} {head} #EEEEEE")
            for (left, right), s in zip(columns, self.sources):
                name = ("this machine" if s.name == HERE else s.name) + (": " + s.why if s.why else "")
                text.append(f"text {LABELS + left + 4} 14 120 sans-bold {'#A03030' if s.why else '#202020'} {name[:max(1, (right - left) // 7)]}")
        for i, k in enumerate(self.shown):
            name, _, least, unit = GRAPHS[k]
            pale, dark = COLORS[list(GRAPHS).index(k)]
            top, bottom = tall_all * i // len(self.shown), tall_all * (i + 1) // len(self.shown) - 1
            high, y = max(1, bottom - top), head + top
            seen = [s.samples[k][left - right:] for (left, right), s in zip(columns, self.sources)]
            # the same height means the same on all machines, but of memory it is all that each has
            whole = scale(max((v for all in seen for v in all if v is not None), default=0), least) if least else None
            text.append(f"fill 0 {y} {LABELS - 1} {high} {pale}")
            text.append(f"fill {LABELS - 1} {y} 1 {high} {dark}")
            if high >= 16:
                text.append(f"text 6 {y + 14} 130 sans-bold #202020 {name}")
            for (left, right), s, all in zip(columns, self.sources, seen):
                full = whole or s.memory
                path, before = [f"M{right - len(all)} {bottom}"], 0
                for x, value in enumerate(all, right - len(all)):
                    tall = min(high, int((value or 0) * high / full + 0.5))
                    if tall != before:
                        path.append(f"H{x}V{bottom - tall}")
                        before = tall
                shapes.append(f'<path fill="{pale}" d="M{left} {top}H{right}V{bottom}H{left}Z"/><path fill="{dark}" d="{"".join(path)}H{right}V{bottom}Z"/>')
                now = short(all[-1], unit) if all and all[-1] is not None else "-"
                if one and high >= 32:
                    text.append(f"text 6 {y + 29} 120 sans #202020 {now}")
                elif not one and high >= 16:
                    of = "" if least or now == "-" else " of " + short(full, unit)
                    text.append(f"text {LABELS + left + 4} {y + 13} 110 sans #202020 {now}{of}")
            if one and high >= 48 or not one and least and high >= 32:
                text.append(f"text 6 {y + (43 if one else 28)} 100 sans {dark} of {short(whole or self.sources[0].memory, unit)}")
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{room}" height="{tall_all}" viewBox="0 0 {room} {tall_all}">{"".join(shapes)}</svg>'
        self.drawn ^= 1                         # never the file that is on the screen: it changes when the text does
        planpi.replace(f"{self.graphs.folder}/{self.drawn}.ppm", None, _image.ppm(svg.encode(), room, tall_all, 0xFFFFFF))
        self.graphs.text = "\n".join([f"picture {LABELS} {head} {room} {tall_all} {self.drawn}.ppm"] + text)

    def choose(self, n):
        _, graph, machine = self.choices[n]
        if graph:
            shown = [g for g in GRAPHS if (g in self.shown) != (g == graph)]
            if not shown:
                return                          # the last one stays
            self.shown = shown
        else:
            left = [s for s in self.sources if s.name != machine]
            if len(left) == len(self.sources):
                left.insert(0 if machine == HERE else len(left), Source(machine))
            if not left:
                return
            self.sources = left
        self.menu()
        try:
            planpi.replace(KEPT, None, f"graphs: {''.join(self.shown)}\nmachines: {' '.join(s.name for s in self.sources)}\n")
        except OSError:
            pass                                # it may not write there: only this time, then

    def run(self):
        w, step = self.w, int(self.every * 1000)
        due = time.ticks_add(self.at, step)
        while True:
            seen = planpi.changes(w.folder)
            if not seen:
                return                          # somebody deleted the folder
            for e in w.poll():
                if e.kind == "close":
                    return w.close()
                if e.kind == "menu" and 0 <= e.values[0] < len(self.choices):
                    self.choose(e.values[0])
                if e.kind in ("menu", "resize"):
                    self.draw()
            left = time.ticks_diff(due, time.ticks_ms())
            if left > 0:
                planpi.wait_change(w.folder, seen, left / 1000)
                continue
            for s in self.sources:
                s.sample()
            self.menu()                         # there may be other machines now
            due = time.ticks_add(due, step)
            if time.ticks_diff(due, time.ticks_ms()) <= 0:      # it was stopped for a while
                due = time.ticks_add(time.ticks_ms(), step)
            if w.get("minimized") != "yes":
                self.draw()


def main(args):
    shown, every, names = "", 1, []
    known = machines()
    while args:
        a = args.pop(0)
        if a == "-T" and args:
            try:
                every = float(args.pop(0))
            except ValueError:
                every = 0
            if not 0.1 <= every <= 3600:
                sys.exit("stats: -T needs seconds, from 0.1 to 3600")
        elif a[:1] == "-" and a[1:] and all(k in GRAPHS for k in a[1:]):
            shown += a[1:]
        elif a[:1] != "-" and a:
            if a not in known:
                sys.exit(f"stats: there is no machine {a}" + (", only " + ", ".join(known) if known else ": Machines in the menu adds one"))
            names += [a] if a not in names else []
        else:
            sys.exit("usage: stats.py [-T seconds] [-" + "".join(GRAPHS) + "] [machine...]\n" + "\n".join(f"  -{k}  {g[0]}" for k, g in GRAPHS.items()))
    kept = settings.load(KEPT)
    names = [HERE] + names if names else [n for n in dict.fromkeys(kept.get("machines", "").split()) if n == HERE or n in known] or [HERE]
    shown = shown or kept.get("graphs", "")
    Stats([k for k in GRAPHS if k in shown] or list(USUAL), names, every).run()


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except FileNotFoundError:                   # the window was removed
        pass
