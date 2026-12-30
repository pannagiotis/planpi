"""term9 [folder]: a terminal whose window is a text, as in Plan 9.

All of it can be marked, copied and changed. What is typed at the end goes to the shell, or to the
program that runs. A program with a window takes the place of this one until it ends; with & at the
end of the line it gets a window of its own. The middle button, or Ctrl and a click, runs a word or
opens what it names. WINDOWS.md has more."""
import os
import re
import sys
import time

import planpi
import plumbing
from editing import ctrl
from planpi import CTRL, DOWN, HOME, LEFT, SHIFT, UP
from panes import COMMANDS, LINES, NAME, Body, Pointer, decode, is_command, quoted
from window import Window

MENU = "Cut|Copy|Paste|Select all|Interrupt|New window"
ESCAPES = re.compile("\x1b\\[[0-9;?]*[A-Za-z]")  # colors and the like, for the other terminal
AT_ONCE = 200000                                # of more than that at a time, only the end is shown
OWN = {"exit", "clear", "history"}


class Screen(Body):
    """The text. "out" is where programs go on writing; what is behind it has been typed, and not sent yet."""

    marked = "#C9CDD3"

    def __init__(self, part):
        super().__init__(part)
        self.out = 0, 0

    def insert_at(self, start, text):           # all changes come through these two, undoing as well
        end = super().insert_at(start, text)
        if start < self.out:
            y, x = self.out
            self.out = y + end[0] - start[0], x + end[1] - start[1] if y == start[0] else x
        return end

    def delete_at(self, start, end):
        super().delete_at(start, end)
        y, x = self.out
        if end <= self.out:
            self.out = y - end[0] + start[0], x - end[1] + start[1] if y == end[0] else x
        elif start < self.out:
            self.out = start

    def print(self, text):
        """What a program shows, before what is being typed."""
        at_end = self.at_end()
        y, x = start = self.out
        end = self.insert_at(start, text)

        def moved(place):
            if place is None or place < start:
                return place
            return place[0] + end[0] - y, place[1] + end[1] - x if place[0] == y else place[1]
        typing = (self.y, self.x) >= start
        self.y, self.x = moved((self.y, self.x))
        self.want = self.x
        self.anchor = moved(self.anchor)
        self.out = end
        self.undos, self.redos = [], []         # the places in them aren't right any more
        extra = len(self.lines) - LINES
        if extra > LINES // 5:
            del self.lines[:extra]
            self.out = max(0, self.out[0] - extra), self.out[1]
            self.y, self.anchor = max(0, self.y - extra), None
            self.x = min(self.x, len(self.lines[self.y]))
            self.top = max(0, self.top[0] - extra), 0
        if typing:
            self.show_cursor()
        elif at_end:
            last = len(self.lines) - 1
            self.top = self.step((last, self.rows_of(last) - 1), 1 - self.rows)

    def end(self):
        return len(self.lines) - 1, len(self.lines[-1])

    def typed(self):
        return self.text_between(self.out, self.end())

    def type(self, text):
        """Puts a text where one types, in place of what is there."""
        self.anchor = None
        if self.out != self.end():
            self.delete_range(self.out, self.end())
        self.go(self.out)
        self.insert_text(text)


class Job:
    def __init__(self, line, pids, out, feed):
        self.line, self.pids, self.out, self.feed = line, pids, out, feed
        self.rest, self.started = b"", time.ticks_ms()

    def running(self):
        return any(planpi.running(pid) for pid in self.pids)

    def tell(self, order):
        for pid in self.pids:
            try:
                with open(f"/proc/{pid}/ctl", "w") as f:
                    f.write(order)
            except OSError:
                pass                            # it has ended

    def close(self):
        """There is nothing more to read for it."""
        if self.feed is not None:
            planpi.feed(self.feed, None)
            self.feed = None

    def read(self, last):
        data = planpi.take(self.out, True) or b""
        if len(data) > AT_ONCE:
            data = data[-AT_ONCE:]
            self.rest = b""
            data = b"\n(...)\n" + data[data.find(b"\n") + 1:]
        text, self.rest = decode(self.rest + data)
        if last and self.rest:
            text += "\ufffd"
        return ESCAPES.sub("", text).replace("\r\n", "\n").replace("\r", "\n")


class Terminal:
    def __init__(self, folder):
        self.folder = folder
        self.w = Window("term9", width=656, height=392)
        self.text = Screen(self.w.add("page", "text", x=0, y=0, width=0, height=0, background="#FFFFFF", act="Run or open", menu=MENU))
        self.text.resize(656, 392)
        self.pointer = Pointer()
        self.job = None                         # the one that gets what is typed
        self.others = []                        # those in the background
        self.lines = []                         # typed, and not run yet
        self.history, self.at, self.typed = [], 0, ""
        self.count = 0
        self.leaving = False
        self.listed = None                      # what Tab was pressed for the last time
        self.told, self.due = None, time.ticks_ms()
        self.prompt()

    def prompt(self):
        if self.text.out[1]:
            self.text.print("\n")
        self.text.print(self.folder + "% ")
        self.w.set(title="term9 " + self.folder)

    # ---- running ----
    def send(self):
        """Enter: what has been typed goes to the program, or to the shell."""
        text = self.text
        lines = text.typed().split("\n")
        text.anchor = None
        text.insert_at(text.end(), "\n")
        text.out = text.end()
        text.go(text.out)
        text.undos, text.redos = [], []
        for line in lines:
            if line.strip() and (not self.history or self.history[-1] != line):
                self.history.append(line)
        self.at = len(self.history)
        self.lines += lines
        self.go_on()

    def go_on(self):
        while self.lines and not self.leaving:
            line = self.lines.pop(0)
            if self.job and self.job.feed is not None:
                planpi.feed(self.job.feed, line + "\n")
            elif not self.job:
                self.run(line)
        self.text.show_cursor()

    def run(self, line):
        line = line.strip()
        word, _, rest = line.partition(" ")
        if word == "exit":
            self.leaving = True
            return
        if word == "clear" and not rest:
            self.clear()
        elif word == "history" and not rest:
            self.text.print("".join(f"{i:5}  {old}\n" for i, old in enumerate(self.history, 1)))
        elif line:
            if word in ("edit", "less") and rest and not set(rest) & set("|<>*?"):      # those need the other terminal's keyboard
                line = "/apps/editor.py " + rest
            elif re.match(r"\w+$", word) and word not in COMMANDS and not os.path.exists(f"/bin/{word}.py") and os.path.exists(f"/apps/{word}.py"):
                line = f"/apps/{line.replace(word, word + '.py', 1)}"
            behind = line.endswith("&")
            self.count += 1
            out = f"{self.w.folder}/shown {self.count}"
            feed = None
            try:
                if behind:
                    folder, pids = planpi.shell(line, self.folder, out)
                else:
                    folder, pids, feed = planpi.shell(line, self.folder, out, True, self.w.folder)
            except PermissionError:
                self.text.print("commands don't run in a space\n")
                self.prompt()
                return
            except (OSError, ValueError) as e:
                self.text.print(f"cannot run it: {e}\n")
                self.prompt()
                return
            job = Job(line, pids, out, feed)
            self.folder = folder
            if behind:
                self.text.print("".join(f"started pid {pid}\n" for pid in pids))
                self.others.append(job)
            elif pids:
                self.job = job
                self.w.set(title="term9 " + line[:60])
                return
            else:                               # the shell has done it itself
                job.close()
                self.text.print(job.read(True))
        self.prompt()

    def look(self):
        """What the programs have shown since the last time."""
        for job in self.others + [self.job] * bool(self.job):
            done = not job.running()            # first, so that nothing comes after the last look
            text = job.read(done)
            if text:
                self.text.print(text)
                self.touch()
            if done:
                job.close()
                if job is self.job:
                    self.job = None
                    self.prompt()
                    self.touch()
                    self.go_on()
                else:
                    self.others.remove(job)

    def clear(self):
        typed = self.text.typed()
        self.text.lines, self.text.quotes = [typed], [""]
        self.text.out, self.text.top = (0, 0), (0, 0)
        self.text.undos, self.text.redos, self.text.anchor = [], [], None
        self.text.go(self.text.end())

    def interrupt(self, order="interrupt"):
        self.lines = []
        self.text.type("")
        if self.job:
            self.job.tell(order)
        else:
            self.prompt()

    # ---- names and words ----
    def complete(self):
        """Tab: the rest of a command's or file's name; the second time, all that would fit."""
        text = self.text
        before = text.text_between(text.out, (text.y, text.x)).split("\n")[-1]
        start = re.split(r"[|&]\s*", before)[-1].lstrip()
        word = start.split(" ")[-1]
        folder, _, begin = word.rpartition("/")
        names = []
        if word == start and "/" not in word:
            names = [name + " " for name in COMMANDS | OWN] + [f[:-3] + " " for d in ("/bin", "/apps") for f in os.listdir(d) if f.endswith(".py")]
        try:
            path = os.path.join(self.folder, folder + "/" if "/" in word else "")
            names += [f + ("/" if os.path.isdir(os.path.join(path, f)) else " ") for f in os.listdir(path)]
        except OSError:
            pass
        names = sorted({n for n in names if n.startswith(begin) and (begin or n[0] != ".")})
        if not names:
            return
        common = os.path.commonprefix(names)
        if len(common) > len(begin):
            text.insert_text(common[len(begin):])
        elif self.listed == before:
            typed = text.typed()
            text.type("")
            text.print("\n" + "  ".join(n.rstrip() for n in names) + "\n")
            self.prompt()
            text.insert_text(typed)
        self.listed = before

    def act(self, place):
        """Runs or opens what has been clicked."""
        text = self.text
        line, sel = text.lines[place[0]], text.selection()
        if sel and sel[0] <= place <= sel[1]:
            if sel[0][0] != sel[1][0]:
                return                          # only within one line
            word = text.text_between(*sel).strip()
        else:
            sel = None
            word = next((m[0] for m in NAME.finditer(line) if m.start() <= place[1] <= m.end()), "")
        if word and is_command(word, self.folder):
            if not self.job:                    # else it would become something that a program reads
                text.type(word)
                self.send()
            return
        found = plumbing.find(f'"{word}"', 1, self.folder) if sel else None
        found = found or plumbing.find(line, place[1], self.folder)
        if found:
            planpi.spawn(*found.args)

    # ---- the mouse and the keyboard ----
    def key(self, k):
        text = self.text
        here, special = (text.y, text.x), k & ~(SHIFT | CTRL)
        typing = here >= text.out
        text.message = ""
        if k == 10 and typing:
            self.send()
        elif k == ctrl("C") and not text.selection():
            self.interrupt()
        elif k == 28:                           # Ctrl-\
            self.interrupt("kill")
        elif k == ctrl("D"):
            if self.job:
                self.job.close()
            elif not text.typed():
                self.leaving = True
        elif k == ctrl("L"):
            self.clear()
            self.text.type("") if self.job else self.prompt()
        elif k == ctrl("U") and typing:
            text.type("")
        elif k == 9 and typing and not self.job:
            self.complete()
        elif k in (UP, DOWN) and typing and self.history:
            if self.at == len(self.history):
                self.typed = text.typed()
            self.at = max(0, min(self.at + (1 if k == DOWN else -1), len(self.history)))
            text.type(self.history[self.at] if self.at < len(self.history) else self.typed)
        elif special == HOME and typing and here[0] == text.out[0] and not k & CTRL:
            if k & SHIFT:
                text.anchor = text.anchor or here
            else:
                text.anchor = None
            text.go(text.out)
        elif k in (8, LEFT) and here == text.out and not text.selection():
            pass                                # the prompt stays
        else:
            text.handle(k)
        text.show_cursor()

    def event(self, e):
        text = self.text
        if e.kind == "key":
            self.key(e.values[0])
        elif e.kind == "resize":
            text.resize(*e.values)
            text.top = text.step(text.top, 0)
            text.show_cursor()
        elif e.kind == "act":
            self.act(text.place(*e.values))
        elif e.kind == "press":
            self.pointer.press(text, *e.values)
        elif e.kind == "drag":
            self.pointer.drag(text, *e.values)
            text.show_cursor()
        elif e.kind == "wheel":
            text.top = text.step(text.top, e.values[0] * 3)
        elif e.kind == "menu":
            what = MENU.split("|")[e.values[0]]
            if what == "New window":
                planpi.spawn(__file__, self.folder)
            elif what == "Interrupt":
                self.interrupt()
            else:
                self.key(ctrl({"Cut": "X", "Copy": "C", "Paste": "V", "Select all": "A"}[what])) if what != "Copy" or text.selection() else None
        if e.kind not in ("wheel", "resize"):
            self.touch()

    # ---- its files ----
    def touch(self):
        if self.due is None:
            self.due = time.ticks_add(time.ticks_ms(), 400)

    def files(self):
        """"text" is all that is in the window; each line written into "do" is run as if it had been typed."""
        folder = self.w.folder
        if self.due is not None and time.ticks_diff(time.ticks_ms(), self.due) >= 0:
            self.due = None
            text = "\n".join(self.text.lines)
            if text != self.told:
                self.told = text
                planpi.replace(folder + "/text.txt", None, text)
        if planpi.changes(folder + "/do"):
            for line in (planpi.take(folder + "/do") or "").split("\n"):
                if line.strip():
                    self.text.type(line)
                    self.send()
                    self.touch()

    def loop(self):
        while True:
            seen = planpi.changes(self.w.folder)
            if not seen:
                break                           # the window is closed
            events = self.w.poll()
            try:
                for e in events:
                    if e.kind == "close":
                        self.leaving = True
                    else:
                        self.event(e)
                self.look()
                self.files()
            except OSError:
                if planpi.changes(self.w.folder):
                    raise
                break
            if self.leaving:
                break
            self.text.draw()
            if not events:
                job = self.job
                wait = (0.05 if time.ticks_diff(time.ticks_ms(), job.started) < 2000 else 0.15) if job else 0.5 if self.others or self.due is not None else None
                planpi.wait_change(self.w.folder, seen, wait)
        if self.job:                            # what is in the background goes on
            self.job.tell("kill")
        self.w.close()


if __name__ == "__main__":
    if "--help" in sys.argv:
        sys.exit(print(__doc__))
    start = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else "/home"
    Terminal(start if os.path.isdir(start) else "/").loop()
