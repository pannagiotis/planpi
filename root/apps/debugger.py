"""debugger [file [line]]: runs a Python program step by step and shows its variables.

F5            runs it, or goes on; Shift+F5: ends it; F6: stops it where it is
F10           the next line, F11: also into functions; Shift+F11: until the function returns
F8            goes on until the line with the cursor
F9            a breakpoint, or a click on the line's number; Shift+F9: only if a condition is true
Ctrl-B        a bookmark; F2, Shift+F2: the next one, the one before

The program is run by /bin/debugrun.py. Breakpoints and bookmarks are kept in /home/debugger/marks."""
import json
import os
import sys
import time

import planpi
from choosing import choose
from editing import Text, ctrl
from editor import Editor
from panes import decode, quoted
from planpi import F1, SHIFT
from window import change, dialog

MARKS = "/home/debugger/marks"
HERE, ABOVE = "#FFE58A", "#DDEBD0"              # behind the line that is next; behind the one that called
STOP, NOTE, PALE = "#D22B2B", "#2F6FD0", "#8A93A0"
RIGHT, BOTTOM, CALLS = 348, 132, 108            # sizes of the parts around the text
TOO_MUCH = 4 << 20                              # bytes that a program may print
KEEP = ("lines", "x", "y", "want", "anchor", "undos", "redos", "group", "changed", "quotes", "scanned", "highlighting",
        "path", "seen", "newline", "top", "left")


def read(path):
    """A file that another program may replace meanwhile: never a part of the old text and a part of the new one."""
    while True:
        seen, text = planpi.changes(path), ""
        try:
            with open(path) as f:
                text = f.read()
        except (OSError, UnicodeError):
            pass
        if planpi.changes(path) == seen:
            return text


class Debugger(Editor):
    title, shape = "Debugger", (940, 640)
    buttons = "Open", "Save", "Run", "Step over", "Step in", "Step out", "Pause", "Stop"
    menu = ("Cut", "Copy", "Paste", "Select all", "Undo", "Redo", "Breakpoint", "Condition", "Run to here", "Bookmark",
            "Next bookmark", "Evaluate", "Arguments")
    widths, before_name = {"Run": 80}, "Debugger: "
    right, below = RIGHT, BOTTOM + 60

    def __init__(self, path=None, line=None):
        self.breaks, self.notes = {}, {}        # {file: {line from 1: condition}}, {file: [line]}
        try:
            marks = json.loads(read(MARKS) or "{}")
            self.breaks = {f: {int(n): str(c) for n, c in lines.items()} for f, lines in marks["breaks"].items()}
            self.notes = {f: [int(n) for n in lines] for f, lines in marks["bookmarks"].items()}
        except (ValueError, KeyError, AttributeError, TypeError):
            pass
        self.kept = {}                          # {file: what KEEP says}: the files that aren't shown
        self.program, self.arguments = path, ""
        self.pid = self.pipe = None             # the program that runs
        self.state = {}
        self.state_text = ""
        self.runs = 0
        self.out, self.at, self.rest = None, 0, b""
        self.output = [""]
        self.answered = 0
        self.open_rows, self.rows_shown = {"\nfar": False}, []
        self.before, self.new = {}, set()       # {function: {path: value}} at the last stop there; what has changed since then
        self.var_top = self.var_at = 0
        self.last_var = 0, -1
        self.said = None                        # why the last run has ended
        self.asked = None                       # when the user wanted a pause
        self.drawn_side, self.shows = {}, 0
        super().__init__(path, line)
        self.w.add("text", "now", x=-RIGHT + 8, y=13, width=-8, height=16)
        self.vars = self.w.add("page", "variables", x=-RIGHT + 4, y=38, width=0, height=-(self.below + CALLS + 4))
        self.w.add("list", "calls", x=-RIGHT + 4, y=-(self.below + CALLS), width=0, height=CALLS)
        self.w.add("page", "output", x=0, y=-(BOTTOM + 56), width=0, height=BOTTOM, scrolls="yes")
        self.w.add("text", "what", x=8, y=-47, width=76, height=16, color="grey")
        self.w.add("field", "input", x=88, y=-52, width=-8, height=26)
        self.draw_side()

    # ---- several files, of which one is shown ----
    def show(self, path, line=None):
        """Shows a file, at a line; returns whether it is there."""
        if path != self.path:
            old = {name: getattr(self, name) for name in KEEP}
            if path in self.kept:
                Text.__init__(self)
                for name, value in self.kept.pop(path).items():
                    setattr(self, name, value)
            elif not os.path.isfile(path) or not self.read(path):
                self.seen = old["seen"]
                return False
            if old["path"] or old["changed"]:
                self.kept[old["path"]] = old
        if line:
            self.go_to(str(line))
        return True

    def open(self):
        path = choose("Open a program, or a file of it", folder=os.path.dirname(self.path) if self.path else None, kinds=("Python", (".py",)))
        if path and self.show(path) and not self.pid:
            self.program = path

    def save(self, new_name=False):
        old = self.path
        done = super().save(new_name)
        if done:
            if old is None or self.program is None:
                self.program = self.path
                for marks in (self.breaks, self.notes):
                    if old in marks:
                        marks[self.path] = marks.pop(old)
            self.keep_marks()
        return done

    def save_all(self):
        """Before the program runs. Returns whether all is in the files."""
        here = self.path, self.y + 1
        for path in [self.path] + [p for p, old in self.kept.items() if old["changed"]]:
            if path != self.path and not self.show(path):
                return False
            if (self.changed or not self.path) and not self.save():
                return False
        if here[0] and here[0] != self.path:
            self.show(*here)
        return True

    def may_close(self):
        for path in [self.path] + [p for p, old in self.kept.items() if old["changed"]]:
            if path != self.path:
                self.show(path)
            if not self.may_leave():
                return False
        return True

    # ---- marks ----
    def keep_marks(self):
        marks = {"breaks": {f: lines for f, lines in self.breaks.items() if f and lines}, "bookmarks": {f: lines for f, lines in self.notes.items() if f and lines}}
        try:
            os.makedirs(os.path.dirname(MARKS), exist_ok=True)
            planpi.replace(MARKS, None, json.dumps(marks))
        except OSError as e:
            self.message = f"The marks are not saved: {e}"

    def give_breaks(self):
        self.keep_marks()
        if self.pid:
            self.order("breaks", breaks=self.breaks_to_give())

    def breaks_to_give(self):
        return {f: {str(n): c for n, c in lines.items()} for f, lines in self.breaks.items() if f and lines}

    def toggle(self, line=None):
        line = line or self.y + 1
        lines = self.breaks.setdefault(self.path, {})
        if line in lines:
            del lines[line]
        else:
            lines[line] = ""
        self.give_breaks()

    def condition(self):
        line = self.y + 1
        lines = self.breaks.setdefault(self.path, {})
        text = dialog("Condition", f"Stop at line {line} only if this is true, such as  n > 10", ("OK", "Cancel"), lines.get(line, ""))
        if text is not None:
            lines[line] = text.strip()
            self.give_breaks()

    def bookmark(self):
        lines = self.notes.setdefault(self.path, [])
        if self.y + 1 in lines:
            lines.remove(self.y + 1)
        else:
            lines.append(self.y + 1)
            lines.sort()
        self.keep_marks()

    def next_bookmark(self, back=False):
        """To the next one, also in the other files that have some."""
        files = sorted(f for f, lines in self.notes.items() if lines and (f == self.path or f and os.path.isfile(f)))
        places = [(f, n) for f in files for n in self.notes[f]]
        if not places:
            self.message = "There are no bookmarks: Ctrl-B sets one"
            return
        here = self.path or "", self.y + 1
        if back:
            place = ([p for p in places if (p[0] or "", p[1]) < here] or places)[-1]
        else:
            place = ([p for p in places if (p[0] or "", p[1]) > here] or places)[0]
        self.show(*place)

    def move_marks(self, first, by):
        """Lines from `first` on, counted from 1, move; those that are gone lose their marks."""
        def moved(n):
            return n if n < first else n + by if n + by >= first else None

        for marks in (self.breaks, self.notes):
            lines = marks.get(self.path)
            if isinstance(lines, dict):
                marks[self.path] = {moved(n): c for n, c in lines.items() if moved(n)}
            elif lines:
                marks[self.path] = [moved(n) for n in lines if moved(n)]

    def insert_at(self, start, text):
        if new := text.count("\n"):
            y, x = start
            whole = not self.lines[y][:x].strip() and (x == 0 or text[-1:] == "\n")     # the line itself goes down
            self.move_marks(y + 1 if whole else y + 2, new)
        return super().insert_at(start, text)

    def delete_at(self, start, end):
        if gone := end[0] - start[0]:
            self.move_marks(start[0] + (1 if start[1] == 0 and end[1] == 0 else 2), -gone)
        super().delete_at(start, end)

    # ---- the program ----
    def is_at(self, *what):
        return bool(self.pid) and self.state.get("is") in what

    def order(self, do, **more):
        planpi.append(self.w.folder + "/orders", json.dumps(dict(more, do=do)) + "\n")

    def start(self, stop=False, until=None):
        if not self.program and not self.path and self.lines == [""]:
            self.message = "Open a program first, or write one"
            return
        if not self.save_all():
            return
        if os.path.isfile("/limits" + self.program):
            if dialog("Debugger", f"{self.program} has limits, but here it would run without them.\nRun it?", ("Run", "Cancel")) != "Run":
                return
        self.runs += 1
        folder = self.w.folder
        for name in ("orders", "state"):
            try:
                planpi.take(f"{folder}/{name}")
            except OSError:
                pass
        with open(folder + "/start", "w") as f:
            f.write(json.dumps({"file": self.program, "arguments": self.arguments, "breaks": self.breaks_to_give(), "stop": stop}))
        self.out, self.at, self.rest = f"{folder}/shown {self.runs}", 0, b""
        self.output = [""]
        self.answered = 0
        self.before, self.new, self.state, self.state_text, self.said, self.asked = {}, set(), {}, "", None, None
        try:
            _, pids, self.pipe = planpi.shell("/bin/debugrun.py " + quoted(folder), os.path.dirname(self.program), self.out, True)
        except (OSError, ValueError) as e:
            self.said = "Programs don't run in a space" if getattr(e, "errno", 0) == 13 else f"Cannot run it: {e}"
            return
        self.pid = pids[0]

    def step(self, do):
        if not self.pid:
            self.start(stop=do != "go")
        elif self.is_at("stopped"):
            self.remember()
            self.order(do)
            self.state["is"] = "running"        # until it says so itself: another click is not meant for the next stop
        elif self.is_at("failed"):
            self.message = "It can't go on: nobody has caught the exception. Stop, and run it again"

    def run_to(self):
        if self.is_at("stopped"):
            self.remember()
            self.order("until", file=self.path, line=self.y + 1)
            self.state["is"] = "running"
        elif not self.pid:
            lines, line = self.breaks.setdefault(self.path, {}), self.y + 1
            had = lines.get(line)
            lines[line] = ""
            self.start()
            if had is None:
                del lines[line]
                self.once = True                # that breakpoint is only for the first time
            else:
                lines[line] = had

    once = False

    def pause(self):
        if self.is_at("running"):
            self.order("pause")
            self.asked = time.ticks_ms()

    def stop(self):
        if self.pid and planpi.running(self.pid):
            planpi.kill(self.pid)
            self.said = self.said or "ended by you"

    def ask_arguments(self):
        text = dialog("Arguments", "What the program finds in sys.argv:", ("OK", "Cancel"), self.arguments)
        if text is not None:
            self.arguments = text.strip()

    def evaluate(self, text=None):
        sel = self.selection()
        text = text or (self.text_between(*sel) if sel else dialog("Evaluate", "Python, with the variables shown:", ("OK", "Cancel"), "") if self.is_at("stopped", "failed") else None)
        if not text or not text.strip():
            return
        if not self.is_at("stopped", "failed"):
            self.message = "Only while the program is stopped"
            return
        self.print(">>> " + text.strip() + "\n")
        self.order("evaluate", text=text.strip(), frame=self.state.get("frame", 0))

    def look(self, frame):
        self.order("look", frame=frame, open=[p for p, on in self.open_rows.items() if on])

    def remember(self):
        """How the variables are now, to show later what has changed."""
        self.before[self.function(self.state)] = {row[3]: row[2] for row in self.state["rows"]}

    @staticmethod
    def function(state):
        """What the variables belong to: how deep it is, and which."""
        return (len(state["stack"]) - state["frame"],) + tuple(state["stack"][state["frame"]][:2])

    def print(self, text):
        """Adds to the output, in rows that fit."""
        wide = max(20, (self.w.size()[0] - 24) // 8)
        lines = (self.output.pop() + text).split("\n")
        for line in lines:
            line = line.rsplit("\r", 1)[-1] if "\r" in line.rstrip("\r") else line.rstrip("\r")
            while len(line) > wide:
                self.output.append(line[:wide])
                line = line[wide:]
            self.output.append(line)
        if len(self.output) > 1200:
            del self.output[:len(self.output) - 1000]

    def hear(self, last=False):
        """What the program has printed."""
        try:
            now = os.stat(self.out).st_size
            if now > self.at or last and self.rest:
                with open(self.out, "rb") as f:
                    if now - self.at > 200000:
                        self.at, self.rest = now - 200000, b""
                        self.print("\n(...)\n")
                    f.seek(self.at)
                    data = f.read(now - self.at)
                self.at += len(data)
                text, self.rest = decode(self.rest + data)
                self.print(text)
        except OSError:
            pass
        if self.at > TOO_MUCH and not self.said:
            self.said = "ended: it prints too much"
            self.stop()

    def follow(self):
        """What has happened to the program since the last time."""
        if not self.pid:
            return
        ended = not planpi.running(self.pid)    # first, so that nothing comes after the last look
        self.hear(ended)
        text = read(self.w.folder + "/state")
        if text and text != self.state_text:
            self.state_text = text
            state = json.loads(text)
            old, self.state = self.state, state
            if state["is"] != "running":
                self.arrive(old, state)
        if ended:
            status = planpi.wait(self.pid)
            self.said = self.said or f"ended, status {status}"
            planpi.feed(self.pipe, None)
            self.pid = self.pipe = self.asked = None
            self.state = {}
            try:
                os.remove(self.out)
            except OSError:
                pass

    def arrive(self, old, state):
        """It is stopped, or shows something else of where it is stopped."""
        self.asked = None
        moved = old.get("is") not in ("stopped", "failed")
        if moved:
            self.w.set(front=state["number"])    # the program may have windows of its own
            here = self.function(state)
            self.before = {place: values for place, values in self.before.items() if place[0] <= here[0]}      # others have returned
            before = self.before.get(here)
            self.new = {r[3] for r in state["rows"] if before is not None and r[2] != before.get(r[3], r[2] if r[0] else None)}
            self.var_top = 0 if before is None else self.var_top
            if self.once:
                self.once = False
                self.give_breaks()
        if moved or old.get("frame") != state["frame"]:
            file, _, line = state["stack"][state["frame"]]
            self.show(file, line)
        if moved and any(self.open_rows.values()):
            self.look(state["frame"])           # the program doesn't know yet what is open
        if state["answer"] and state["answer"][0] != self.answered:
            self.answered, text = state["answer"]
            if text:
                self.print(text.rstrip("\n") + "\n")

    # ---- drawing ----
    def margin(self):
        return super().margin() + 2

    def front(self, y, width):
        n = y + 1
        lines = self.breaks.get(self.path) or {}
        dot = ("◆" if lines[n] else "■") if n in lines else " "
        return dot + ("▌" if n in (self.notes.get(self.path) or ()) else " ") + super().front(y, width - 2)

    def decorate(self, row, y, inks, shades):
        inks[-1] = f"{row} 2 {self.margin() - 2} #A0A8B4"
        inks.append(f"{row} 0 1 {STOP}")
        inks.append(f"{row} 1 2 {NOTE}")
        if self.is_at("stopped", "failed"):
            file, _, line = self.state["stack"][self.state["frame"]]
            if file == self.path and line == y + 1:
                color = "#F6B9B4" if self.state["is"] == "failed" else ABOVE if self.state["frame"] else HERE
                shades.append(f"{row} 0 {self.margin() + self.columns} {color}")

    def put(self, name, text=None, **properties):
        """Changes a part, if it isn't so already."""
        now = text, properties
        if self.drawn_side.get(name) != now:
            self.drawn_side[name] = now
            change(f"{self.w.folder}/{name}", text, **properties)

    def draw_side(self):
        state = self.state
        stopped = self.is_at("stopped", "failed")
        if not self.pid:
            text, color = self.said or "not running", "grey"
        elif state.get("is") == "failed":
            text, color = state["why"], "red"
        elif stopped:
            text, color = "stopped" + (f": {state['why']}" if state["why"] else ""), "#9A6A00"
        elif self.asked is not None and time.ticks_diff(time.ticks_ms(), self.asked) > 1000:
            text, color = "it waits; stops at its next line", "#9A6A00"
        else:
            text, color = "running", "green"
        self.put("now", text.split("\n")[0][:(RIGHT - 16) // 8], color=color)
        self.put("Run", "Continue" if self.pid else "Run")
        self.put("what", "Evaluate" if stopped else "Input" if self.pid else "")
        self.rows_shown = state.get("rows", []) if stopped else []
        height = self.w.size()[1] - 38 - self.below - CALLS - 4
        fits, wide = max(1, (height - 8) // 16), (RIGHT - 20) // 8
        self.var_top = max(0, min(self.var_top, len(self.rows_shown) - fits))
        lines, inks = [], []
        for row, (deep, name, value, path, sign) in enumerate(self.rows_shown[self.var_top:self.var_top + fits]):
            start = "  " * deep + {"+": "► ", "-": "▼ "}.get(sign, "  ")
            name = one_line(name)
            left = f"{start}{name}".ljust(14) + " "
            lines.append(f"{left}{one_line(value)}"[:wide])
            title = path in ("\nfar", "\nnear", "\ncode")
            inks.append(f"{row} 0 {len(start)} {PALE}")
            inks.append(f"{row} {len(start)} {min(len(left), wide)} {PALE if title else '#1F54C4'}")
            if path in self.new and len(left) < wide:
                inks.append(f"{row} {len(left)} {wide} {STOP}")
        self.put("variables", "\n".join(lines), inks=", ".join(inks), scroll=f"{self.var_top} {fits} {len(self.rows_shown)}")
        calls = [f"{name if name and name != '<module>' else 'the program'}   {os.path.basename(file)}:{line}" for file, name, line in state.get("stack", [])] if stopped else []
        self.put("calls", "\n".join(one_line(c) for c in calls), selected=state.get("frame", 0) if calls else None)
        shown = "\n".join(self.output)
        if self.drawn_side.get("shown") != shown:
            self.drawn_side["shown"] = shown
            self.shows += 1
            change(self.w.folder + "/output", shown, top=f"{len(self.output)} {self.shows}")

    # ---- the mouse, in the variables ----
    def point(self, y):
        n = self.var_top + max(0, y - 4) // 16
        if n >= len(self.rows_shown):
            return
        _, name, value, path, sign = self.rows_shown[n]
        now, (then, before) = time.ticks_ms(), self.last_var
        self.last_var = now, n
        if before == n and time.ticks_diff(now, then) < 500 and not sign:
            self.last_var = 0, -1
            self.change_value(name, value, path)
        elif sign:
            self.open_rows[path] = sign == "+"
            self.look(self.state["frame"])

    def change_value(self, name, value, path):
        if path != name or not (name[0].isalpha() or name[0] == "_"):
            dialog(name, value)                 # a part of something: only to read
            return
        new = dialog(name, "Its value, or another one, as in Python:", ("Change", "Cancel"), value)
        if new is not None and new.strip() and new != value and self.is_at("stopped", "failed"):
            self.evaluate(f"{name} = {new.strip()}")

    # ---- everything together ----
    actions = dict(Editor.actions)
    actions.update({"Run": lambda self: self.step("go"), "Step over": lambda self: self.step("over"), "Step in": lambda self: self.step("in"),
                    "Step out": lambda self: self.step("out"), "Pause": pause, "Stop": stop, "Open": open, "Save": save, "Breakpoint": toggle,
                    "Condition": condition, "Run to here": run_to, "Bookmark": bookmark, "Next bookmark": next_bookmark,
                    "Evaluate": evaluate, "Arguments": ask_arguments})
    commands = dict(Editor.commands)
    commands.update({ctrl("B"): bookmark, ctrl("O"): open, ctrl("S"): save})
    keys = {F1 + 4: "Run", SHIFT | F1 + 4: "Stop", F1 + 5: "Pause", F1 + 7: "Run to here", F1 + 8: "Breakpoint", SHIFT | F1 + 8: "Condition",
            F1 + 9: "Step over", F1 + 10: "Step in", SHIFT | F1 + 10: "Step out", F1 + 1: "Next bookmark"}

    def event(self, e):
        if e.kind == "key" and e.values[0] in self.keys:
            self.message = ""
            self.actions[self.keys[e.values[0]]](self)
        elif e.kind == "key" and e.values[0] == SHIFT | F1 + 1:
            self.next_bookmark(True)
        elif e.kind == "enter" and e.name == "input":
            text = self.w["input"].text
            self.w["input"].text = ""
            if self.is_at("stopped", "failed"):
                self.evaluate(text)
            elif self.pid:
                self.print(text + "\n")
                planpi.feed(self.pipe, text + "\n")
        elif e.kind == "select" and e.name == "calls":
            if self.is_at("stopped", "failed") and 0 <= e.values[0] < len(self.state["stack"]):
                self.new = set()
                self.look(e.values[0])
        elif e.name == "variables":
            if e.kind == "press":
                self.point(e.values[1])
            elif e.kind == "wheel":
                self.var_top += e.values[0] * 3
        elif e.name in ("output", "calls", "input"):
            pass
        elif e.kind == "press" and e.values[0] < 4 + (self.margin() - 1) * 8:
            y = self.top + (e.values[1] - 4) // 16
            if 0 <= y < len(self.lines):
                self.last_press = 0, None
                self.toggle(y + 1)
        else:
            return super().event(e)
        return e.name != "variables" and e.kind not in ("select", "press")

    def run(self):
        while True:
            seen = planpi.changes(self.w.folder)
            if not seen:                        # somebody deleted the window
                return self.stop()
            events = self.w.poll()
            follow, before = False, (self.path, self.y)
            for e in events:
                if e.kind == "close":
                    if self.may_close():
                        self.stop()
                        self.w.close()
                        return
                    continue
                try:
                    follow = self.event(e) or follow and e.kind != "wheel"
                except MemoryError:
                    self.message = "Out of memory: that change is too large"
            self.follow()
            self.draw(follow or before != (self.path, self.y))
            self.draw_side()
            if not events:
                planpi.wait_change(self.w.folder, seen, 0.3 if self.pid else None)


def one_line(text):
    """Text that takes one row, whatever is in it."""
    return "".join(c if c >= " " and not "\x7f" <= c < "\xa0" else " " for c in text)


if __name__ == "__main__":
    if "--help" in sys.argv:
        sys.exit(print(__doc__))
    Debugger(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else None, sys.argv[2] if len(sys.argv) > 2 else None).run()
