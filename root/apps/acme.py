"""acme [files or folders]: files, folders and commands side by side, where any word can be a button.

As in Plan 9: the middle button, or Ctrl and a click, runs a word if it is a command, and opens
what it names if not. Each pane is a folder of files in the window's folder. WINDOWS.md has more."""
import os
import re
import sys
import time

import admin
import planpi
import plumbing
import settings
from choosing import choose
from editing import Text, character, ctrl, shown
from panes import NAME, PHRASE, Body, Pointer, decode, is_command, quoted
from saving import failure, stamp
from window import Window, change, dialog

BAR = 24                                        # height of the line at the top of a pane
LEAST = BAR + 1                                 # of a pane
MENU = "Cut|Copy|Paste|Select all|Undo|Redo"
WORDS = ("New column", "Close column", "Save all", "New", "Save", "Help", "Exit", "Undo", "Redo", "Find", "Close",
         "Reload", "Stop", "Clear", "Cut", "Copy", "Paste")
OUTPUT = "+output"                              # a pane for what commands show
TOO_MUCH = 4 << 20                              # for one command
AT_ONCE = 200000                                # more than that at a time can't be read by anybody: only its end is shown
PAPER = "#FFFFEA"
BLUE, BLUE_MARKED = "#E6F6FA", "#A5DDE8"
DEFAULTS = {"top": "New column  Save all  Help  Exit", "column": "New  Close column", "file": "Save  Undo  Find  Close",
            "folder": "Reload  Close", "output": "Stop  Clear  Close", "columns": "2"}

GUIDE = """Any word here can be a button. The middle button, or Ctrl and a click, runs a word if it is a \
command, and opens it if it is something else. Try it with these:

    ls
    uptime
    /home/documents
    /welcome.txt
    /home/settings/acme

What a command shows comes into a pane called +output. Point at a file name or an error there, \
and that opens, too.

Commands of several words: mark them with the mouse first, then do the same on them:

    grep -n text /home/settings/plumber

The line at the top of a pane is yours. Write words there, with two spaces between them, and \
they are buttons: your own menu. Enter runs the one where the cursor is. The name in front is \
the file; change it and click Save to give it another one.

For marked text, or all of it if nothing is marked:

    |sort     puts what the command makes of it in its place
    >wc       only shows what the command makes of it
    <uptime   puts what the command shows there

The square in front of a name moves the pane: drag it. A click on it gives the pane more room. \
The square of a column makes it wider. It is dark when changes aren't saved.

Ctrl-S saves, Ctrl-F finds, Ctrl-N finds the next one, Ctrl-G goes to a line. Ctrl-C, Ctrl-X, \
Ctrl-V, Ctrl-Z and Ctrl-Y are as everywhere. The words that new panes get are in /home/settings/acme
"""


def write(path, text):
    """Writes one of a pane's files; returns its planpi.changes() then."""
    try:
        planpi.replace(path, None, text)
    except OSError:
        pass                                    # no room, or the window has just been closed
    return planpi.changes(path)


class Bar(Text):
    """The line at the top of a pane, a column or the window."""

    def __init__(self, part, text, name=""):
        super().__init__(name + ("  " if name else "") + text)
        self.part, self.name = part, name
        self.left, self.columns = 0, 10
        self.drawn = None
        self.go((0, len(self.lines[0])))

    line = property(lambda self: self.lines[0])

    def insert_text(self, text):
        super().insert_text(text.replace("\n", " "))

    def wanted(self):
        """The name as it is written there now."""
        if self.line == self.name or self.line.startswith(self.name + "  "):
            return self.name
        return self.line.split("  ")[0].strip()

    def rename(self, name):
        rest = self.line[len(self.wanted()):]
        self.lines = [name + (rest or "  ")]
        self.name = name
        self.undos, self.redos, self.anchor = [], [], None
        self.go((0, len(self.line)))

    def resize(self, width):
        self.columns = max(4, (width - 8) // 8 - 3)

    def place(self, x, y):
        return 0, character(self.line, max(0, (x - 1) // 8 - 3 + self.left))

    def draw(self, focus, dark=False, named=False, square=True):
        self.left = min(self.left, max(0, len(self.line) - self.columns)) if focus is self else 0      # else its beginning is seen
        if focus is not self:
            pass
        elif self.x < self.left:
            self.left = max(0, self.x - 8)
        elif self.x > self.left + self.columns:
            self.left = self.x - self.columns
        end = self.left + self.columns
        sel = self.selection()
        shade = f"0 {max(sel[0][1], self.left) - self.left + 3} {min(sel[1][1], end) - self.left + 3} {BLUE_MARKED}" if sel else None
        bold = len(self.wanted()) - self.left if named else 0
        now = ("   " + shown(self.line)[self.left:end], shade, f"0 {self.x - self.left + 3}" if focus is self else None,
               f"0 3 {min(bold, self.columns) + 3} bold" if bold > 0 else None,
               f"0 0 2 1 {'#2F4FA0' if dark else '#FFFFFF'} trbl #5C78B4" if square else None)
        if now != self.drawn:
            self.drawn = now
            change(self.part.folder, now[0], shades=now[1], cursor=now[2], styles=now[3], areas=now[4])


class Pane:
    """kind: file, folder or output. path: the file or folder; None: it has no name yet."""

    def __init__(self, app, kind, path, name, text=""):
        self.app, self.kind, self.path = app, kind, path
        self.column = None
        self.height = LEAST
        self.shape = None
        self.newline = "\n"
        self.seen = None                        # stamp() of the file or folder
        app.count += 1
        self.id = str(app.count)
        self.box = app.w.add("box", self.id, x=0, y=0, width=1, height=1)
        words = app.settings[kind]
        if path:
            words = words.replace("$file", quoted(path)).replace("$folder", quoted(self.folder()))
        self.bar = Bar(self.box.add("page", "bar", x=0, y=0, width=0, height=BAR, background=BLUE, act="Run or open", menu=MENU), words, name)
        self.body = Body(self.box.add("page", "text", x=0, y=BAR, width=0, height=0, background=PAPER, act="Run or open", menu=MENU), text)
        self.body.highlighting = kind == "file" and bool(path) and path.endswith(".py")
        self.told = None, None                  # the texts that are in the files "tag" and "body"
        self.files = 0, 0
        self.due = time.ticks_ms()              # when they are to be written; None: they are right
        self.gone = False

    def folder(self):
        """Where commands run, and names belong to."""
        path = self.path
        if self.kind == "file":
            path = os.path.dirname(path) if path else self.app.folder
        return path if os.path.isdir(path) else "/"

    def unsaved(self):
        return self.kind == "file" and self.body.changed

    # ---- files ----
    def load(self):
        """Reads the file or folder; returns the text, or None."""
        path = self.path
        self.seen = stamp(path)
        if self.kind == "folder":
            try:
                names = sorted(n for n in os.listdir(path) if n[0] != ".")
                return "\n".join(n + "/" if os.path.isdir(os.path.join(path, n)) else n for n in names) + "\n"
            except OSError:
                return ""
        try:
            with open(path) as f:
                text = f.read()
        except FileNotFoundError:
            self.app.say("A new file: Save makes it")
            return ""
        except UnicodeError:
            self.app.say(f"{path} is not a UTF-8 text")
            return None
        except OSError as e:
            self.app.say(f"Cannot open {path}: {e}")
            return None
        self.newline = "\r\n" if "\r\n" in text and text.count("\r\n") == text.count("\n") else "\n"
        return text.replace("\r\n", "\n") if self.newline == "\r\n" else text

    def reload(self):
        if not self.path or self.kind == "output":
            return
        if self.unsaved() and dialog("acme", f"Forget the changes to {self.path}?", ("Forget", "Cancel")) != "Forget":
            return
        text = self.load()
        if text is not None:
            if text != "\n".join(self.body.lines):
                self.body.replace_all(text)
            self.body.changed = False

    def save(self):
        """Returns whether the text is in the file now."""
        if self.kind == "folder":
            return True
        path = self.bar.wanted()
        chosen = False
        named = path and (self.path or path != self.bar.name)
        if self.kind == "output" and path == self.bar.name or not named:
            path = choose("Save as", "Save", self.folder(), save="")
            if not path:
                return False
            chosen = True
        path = os.path.normpath(os.path.join(self.folder(), path.strip()))
        if os.path.isdir(path) or not os.path.isdir(os.path.dirname(path)):
            self.app.say(f"{path} is a folder" if os.path.isdir(path) else f"There is no folder {os.path.dirname(path)}")
            return False
        now = stamp(path)
        if now and not chosen and (path != self.path or now != self.seen):
            question = "exists already." if path != self.path else "was changed by another program."
            if dialog("acme", f"{path} {question}\nReplace it?", ("Replace", "Cancel")) != "Replace":
                return False
        try:
            admin.write(path, self.newline.join(self.body.lines))
        except PermissionError as e:
            self.app.say(f"{path} was not changed: {e}")
            return False
        except OSError as e:
            self.app.say(failure(path, e))
            return False
        self.seen = stamp(path)
        if self.kind == "output":               # the pane goes on being the output
            self.app.say(f"Saved in {path}")
            return True
        self.path = path
        self.bar.rename(path)
        self.body.highlighting = path.endswith(".py")
        self.body.quotes = [""]
        self.body.changed = False
        self.app.say("Saved")
        return True

    def look(self):
        """The file or folder may have changed."""
        if not self.path or self.kind == "output" or self.unsaved():
            return
        if self.kind == "file" and planpi.is_far(self.path):
            return                              # looking all the time would keep its computer busy; Reload does it
        seen = planpi.changes(self.path)
        if seen != self.seen and seen:
            text = self.load()
            if text is not None and text != "\n".join(self.body.lines):
                self.body.replace_all(text)
                self.body.changed = False
                self.touch()

    # ---- the files of the pane, for other programs ----
    def tell(self):
        """Writes "tag" and "body", a moment after a change."""
        if self.due is None or time.ticks_diff(time.ticks_ms(), self.due) < 0:
            return
        self.due = None
        texts = self.bar.line, "\n".join(self.body.lines)
        self.files = tuple(seen if text == old else write(f"{self.box.folder}/{name}", text)
                           for name, text, old, seen in zip(("tag", "body"), texts, self.told, self.files))
        self.told = texts

    def listen(self):
        """Takes what other programs have written."""
        folder = self.box.folder
        for i, name in enumerate(("tag", "body")):
            seen = planpi.changes(f"{folder}/{name}")
            if seen and seen != self.files[i] and self.files[i]:
                try:
                    with open(f"{folder}/{name}") as f:
                        text = f.read()
                except (OSError, UnicodeError):
                    continue
                self.files = (seen, self.files[1]) if i == 0 else (self.files[0], seen)
                self.told = (text, self.told[1]) if i == 0 else (self.told[0], text)
                if i:
                    self.body.replace_all(text)
                else:
                    self.bar.lines = [text.split("\n")[0]]
                    self.bar.undos, self.bar.redos, self.bar.anchor = [], [], None
                    self.bar.go((0, len(self.bar.line)))
                self.touch()
        for name in ("append", "do"):
            if planpi.changes(f"{folder}/{name}"):
                try:
                    text = planpi.take(f"{folder}/{name}")
                except (OSError, UnicodeError):
                    text = None
                if text and name == "append":
                    self.body.append(text)
                    self.body.changed = True
                    self.touch()
                for line in (text or "").split("\n") if name == "do" else ():
                    if line.strip() and not self.gone:
                        self.app.do(line.strip(), self)

    def touch(self):
        if self.due is None:
            self.due = time.ticks_add(time.ticks_ms(), 400)

    def draw(self):
        self.bar.draw(self.app.focus, self.unsaved(), True)
        if self.height > LEAST + 8:
            self.body.draw()


class Column:
    def __init__(self, app, x, width):
        app.count += 1
        self.id = f"column {app.count}"
        self.x, self.width = x, width
        self.panes = []
        self.shape = None
        self.bar = Bar(app.w.add("page", self.id, x=x, y=BAR, width=width, height=BAR, background=BLUE, act="Run or open", menu=MENU), app.settings["column"])


class Job:
    """A command that runs. mode: "" shows what it says in the output's pane, "|" and "<" put it into a text."""

    def __init__(self, line, pids, out, pane, mode, source, sel):
        self.line, self.pids, self.out, self.pane = line, pids, out, pane
        self.mode, self.source, self.sel = mode, source, sel
        self.at, self.rest, self.text = 0, b"", ""

    def running(self):
        return any(planpi.running(pid) for pid in self.pids)

    def stop(self):
        for pid in self.pids:
            if planpi.running(pid):
                planpi.kill(pid)

    def read(self, last):
        """What is new in the file."""
        skipped = False
        try:
            size = os.stat(self.out).st_size
            if size == self.at and not last:
                return ""
            if self.mode not in ("|", "<") and size - self.at > AT_ONCE:
                self.at, self.rest, skipped = size - AT_ONCE, b"", True
            with open(self.out, "rb") as f:
                f.seek(self.at)
                data = f.read(size - self.at)   # not more: it may grow faster than it is read
        except OSError:
            return ""
        self.at += len(data)
        if skipped:
            data = b"\n(...)\n" + data[data.find(b"\n") + 1:]
        text, self.rest = decode(self.rest + data)
        if last and self.rest:
            text, self.rest = text + "\ufffd", b""
        return text


class Acme:
    def __init__(self, names):
        self.settings = dict(DEFAULTS)
        self.settings.update(settings.load("/home/settings/acme"))
        self.count = 0
        self.jobs = []
        self.columns = []
        self.folder = "/home/documents" if os.path.isdir("/home/documents") else "/home"
        self.pointer = Pointer()
        self.grab = self.focus = None
        width, height = screen_size()
        width, height = min(width - 60, 900), min(height - 100, 600)
        self.w = Window("acme", width=width, height=height, background="#8A93B0")
        self.width, self.height = width, height
        self.bar = Bar(self.w.add("page", "bar", x=0, y=0, width=-320, height=BAR - 1, background=BLUE, act="Run or open", menu=MENU), self.settings["top"])
        self.w.add("box", "behind", x=-320, y=0, width=320, height=BAR - 1, background=BLUE)
        self.message = self.w.add("text", "message", x=-318, y=4, width=310, height=16, align="right", color="#A03010", background=BLUE)
        self.said = self.shown = ""
        count = self.settings["columns"]
        for _ in range(max(1, min(int(count), 4)) if count.isdigit() else 2):
            self.new_column()
        first = self.columns[0]
        for name in names:
            self.show(os.path.abspath(name), None, first)
        if not names:
            self.show(self.folder, None, first)
            self.help(self.columns[-1])
        panes = self.panes()
        self.focus = panes[0].body if panes else self.bar
        self.set_focus(self.focus)

    def panes(self):
        return [p for c in self.columns for p in c.panes]

    def say(self, text):
        self.said = text

    # ---- columns and panes ----
    def arrange(self):
        """Puts everything in its place."""
        self.bar.resize(self.width - 320)
        for column in self.columns:
            right = column is self.columns[-1]
            width = column.width - (0 if right else 2)
            if column.shape != (column.x, width):
                column.shape = column.x, width
                column.bar.part.set(x=column.x, width=width, height=BAR - 1)
                column.bar.resize(width)
            y = 2 * BAR
            for pane in column.panes:
                shape = column.x, y, width, max(pane.height - 1, 1)
                if shape != pane.shape:
                    pane.shape = shape
                    pane.box.set(x=shape[0], y=y, width=width, height=shape[3])
                    pane.bar.resize(width)
                    pane.body.resize(width, shape[3] - BAR)
                y += pane.height

    def room(self):
        return self.height - 2 * BAR

    def fit(self, column):
        """Makes the panes of a column fill it: what is too much or too little is shared by size."""
        panes = column.panes
        if not panes:
            return
        spare = max(0, self.room() - LEAST * len(panes))
        sizes = [max(p.height - LEAST, 0) for p in panes]
        total = sum(sizes)
        for pane, size in zip(panes, sizes):
            pane.height = LEAST + (spare * size // total if total else spare // len(panes))
        largest = max(panes, key=lambda p: p.height)
        largest.height += max(0, self.room() - sum(p.height for p in panes))

    def resize(self, width, height):
        old, self.width, self.height = self.width, width, height
        for column in self.columns:
            column.x = column.x * width // old
        for column, x in zip(self.columns, [c.x for c in self.columns[1:]] + [width]):
            column.width = x - column.x
            self.fit(column)

    def new_column(self):
        if self.columns:
            widest = max(self.columns, key=lambda c: c.width)
            if widest.width < 300:
                self.say("There is no room for one more column")
                return
            half = widest.width // 2 if len(self.columns) > 1 else widest.width * 2 // 5
            column = Column(self, widest.x + half, widest.width - half)
            widest.width = half
            self.columns.insert(self.columns.index(widest) + 1, column)
        else:
            self.columns.append(Column(self, 0, self.width))

    def close_column(self, column):
        if len(self.columns) == 1:
            self.say("It is the only column")
            return
        if not self.may_leave(column.panes):
            return
        for pane in list(column.panes):
            self.remove(pane)
        i = self.columns.index(column)
        self.columns.remove(column)
        if i:
            self.columns[i - 1].width += column.width
        else:
            self.columns[0].x, self.columns[0].width = 0, self.columns[0].width + column.width
        column.bar.part.remove()
        if self.focus is column.bar:
            self.set_focus(self.bar)

    def add(self, pane, column):
        """Puts a new pane below the largest one, which gives half of its room."""
        pane.column = column
        if column.panes:
            largest = max(column.panes, key=lambda p: p.height)
            pane.height = max(LEAST, largest.height // 2)
            largest.height -= pane.height
            column.panes.insert(column.panes.index(largest) + 1, pane)
        else:
            column.panes.append(pane)
        self.fit(column)
        self.arrange()

    def move(self, pane, x, y):
        """The user has dragged a pane to a place in the window."""
        old = pane.column
        column = next((c for c in reversed(self.columns) if x >= c.x), self.columns[0])
        at = old.panes.index(pane)
        old.panes.remove(pane)
        if at:                                  # the one above has its room
            old.panes[at - 1].height += pane.height
        elif old.panes:
            old.panes[0].height += pane.height
        top, below = 2 * BAR, None
        for other in column.panes:
            if y < top + other.height:
                below = other
                break
            top += other.height
        if below is None:
            below = column.panes[-1] if column.panes else None
            top -= below.height if below else 0
        if below is None:
            column.panes.append(pane)
        else:
            i = column.panes.index(below)
            if y < top + BAR // 2 and i == 0:   # above all others
                pane.height = max(LEAST, below.height // 2)
                below.height -= pane.height
                column.panes.insert(0, pane)
            else:
                above = max(LEAST, min(y - top, below.height - LEAST))
                pane.height, below.height = max(LEAST, below.height - above), above
                column.panes.insert(i + 1, pane)
        pane.column = column
        self.fit(old)
        self.fit(column)

    def grow(self, pane):
        """As much room as possible; the second time, all have the same."""
        others = [p for p in pane.column.panes if p is not pane]
        full = all(p.height <= LEAST for p in others)
        for p in others:
            p.height = LEAST
        pane.height = LEAST if full else self.room()
        self.fit(pane.column)

    def see(self, pane):
        """Makes sure that some of the text can be seen."""
        if pane.height < BAR + 5 * 16:
            pane.height += 200
            self.fit(pane.column)
        self.arrange()

    def remove(self, pane):
        for job in [j for j in self.jobs if j.pane is pane]:
            self.end(job)
        column, i = pane.column, pane.column.panes.index(pane)
        column.panes.remove(pane)
        if column.panes:
            column.panes[max(i - 1, 0)].height += pane.height
        self.fit(column)
        pane.gone = True
        pane.box.remove()
        if self.focus in (pane.bar, pane.body):
            left = column.panes or self.panes()
            self.set_focus(left[max(0, min(i, len(left)) - 1)].body if left else self.bar)

    def may_leave(self, panes):
        """Whether these panes can go: their texts are saved, or not wanted."""
        unsaved = [p for p in panes if p.unsaved()]
        if not unsaved:
            return True
        names = "\n".join(p.path or "New text" for p in unsaved[:8])
        answer = dialog("acme", f"Save the changes to\n{names}?", ("Save", "Don't save", "Cancel"))
        return answer == "Don't save" or answer == "Save" and all(p.save() for p in unsaved)

    # ---- opening ----
    def show(self, path, line=None, column=None, source=None):
        """A file or folder in a pane: the one that it has, or a new one."""
        path = os.path.normpath(path)
        kind = "folder" if os.path.isdir(path) else "file"
        pane = next((p for p in self.panes() if p.path == path and p.kind == kind), None)
        if not pane:
            if column is None:
                source = source or self.pane_of(self.focus)
                column = source.column if source else self.columns[0]
                if source and source.kind == "folder" and kind == "file" and column is not self.columns[-1]:
                    column = self.columns[self.columns.index(column) + 1]
            pane = Pane(self, kind, path, path.rstrip("/") + "/" if kind == "folder" else path)
            text = pane.load()
            if text is None:
                pane.box.remove()
                return None
            pane.body.insert_at((0, 0), text)
            self.add(pane, column)
        self.see(pane)
        if line:
            pane.body.go_to(line)
        self.set_focus(pane.body)
        return pane

    def output(self, folder):
        """The pane for what commands in a folder show."""
        for pane in self.panes():
            if pane.kind == "output" and pane.path == folder and pane.bar.name != "+guide":
                return pane
        pane = Pane(self, "output", folder, folder.rstrip("/") + "/" + OUTPUT)
        self.add(pane, self.columns[-1])
        return pane

    def help(self, column=None):
        pane = next((p for p in self.panes() if p.bar.name == "+guide"), None)
        if not pane:
            pane = Pane(self, "output", "/", "+guide", GUIDE)
            pane.bar.lines = ["+guide  Close"]
            self.add(pane, column or self.columns[-1])
        self.see(pane)

    def open(self, line, at, pane, base):
        """Opens what a text names. Returns whether there was something."""
        found = plumbing.find(line, at, base)
        if not found:
            return False
        if found.args[0] == "/apps/editor.py" and len(found.args) > 1:
            number = found.args[2] if len(found.args) > 2 else ""
            self.show(found.args[1], int(number) if number.isdigit() else None, None, pane)
        elif found.args[0] == "/apps/files.py" and len(found.args) > 1:
            self.show(found.args[1], None, None, pane)
        else:
            self.say(found.label)
            planpi.spawn(*found.args)
        return True

    # ---- commands ----
    def own(self, text):
        """(word, the rest) if it is one of acme's own."""
        for word in WORDS:
            if text == word or text.startswith(word + " "):
                return word, text[len(word):].strip()
        return None

    def do(self, text, pane=None, column=None):
        """Runs or opens a text, as if it had been clicked."""
        folder = pane.folder() if pane else self.folder
        if pane:
            pane.touch()
        own = self.own(text)
        if own and self.command(own[0], own[1], pane, column):
            return
        if text.isdigit() and pane:
            pane.body.go_to(int(text))
        elif is_command(text, folder):
            self.run(text, pane)
        elif not self.open(f'"{text}"', 1, pane, folder) and not self.open(text, 0, pane, folder):
            self.say(f"Nothing to run or open: {text[:30]}")

    def command(self, word, rest, pane, column):
        """Returns whether it means something here."""
        if word == "New column":
            self.new_column()
        elif word == "Close column":
            column = column or pane and pane.column
            if not column:
                return False
            self.close_column(column)
        elif word == "Save all":
            unsaved = [p for p in self.panes() if p.unsaved()]
            if all(p.save() for p in unsaved):
                self.say(f"Saved {len(unsaved)} files" if len(unsaved) != 1 else "Saved 1 file")
        elif word == "New":
            if rest:
                self.show(os.path.join(pane.folder() if pane else self.folder, rest), None, column or pane and pane.column)
            else:
                new = Pane(self, "file", None, "New text")
                near = pane or self.pane_of(self.focus)
                self.add(new, column or (near.column if near else self.columns[-1]))
                self.see(new)
                self.set_focus(new.body)
        elif word == "Help":
            self.help()
        elif word == "Exit":
            self.exit()
        elif not pane:
            return False
        elif word == "Close":
            if self.may_leave([pane]):
                self.remove(pane)
        elif word == "Save":
            pane.save()
        elif word == "Reload":
            pane.reload()
        elif word == "Stop":
            jobs = [j for j in self.jobs if j.pane is pane]
            for job in jobs:
                job.stop()
            self.say("" if jobs else "Nothing is running")
        elif word == "Clear":
            pane.body.select_all()
            pane.body.delete_selection()
        elif word == "Find":
            self.find(pane, rest)
        else:
            self.edit(pane.body, word)
        return True

    def edit(self, text, word):
        """Cut, Copy and so on, in a text."""
        text.handle(ctrl({"Cut": "X", "Copy": "C", "Paste": "V", "Select all": "A", "Undo": "Z", "Redo": "Y"}[word]))

    def find(self, pane, what=""):
        body = pane.body
        sel = body.selection()
        if not what and sel and sel[0][0] == sel[1][0]:
            what = body.text_between(*sel)
        if not what:
            what = dialog("Find", "Text (Ctrl-N finds the next one):", ("Find", "Cancel"), body.last_search)
        if what:
            body.find(what)
            body.show_cursor()
            self.set_focus(body)

    def run(self, text, source):
        """Starts a command. What it shows arrives in look()."""
        text = " ".join(text.split("\n")).strip()
        folder = source.folder() if source else self.folder
        words = text.split(" ", 1)
        if words[0] in ("edit", "less") and len(words) > 1 and not set(words[1]) & set("|<>*?"):     # there is no keyboard for them
            self.show(os.path.join(folder, words[1].strip(" \"'")), None, None, source)
            return
        mode = text[0] if text[0] in "|<>" else ""
        line, sel, given = text[len(mode):].strip(), None, None
        if mode and not source:
            self.say("That needs a text")
            return
        if mode:
            body = source.body
            end = len(body.lines) - 1, len(body.lines[-1])
            sel = body.selection() or (((body.y, body.x),) * 2 if mode == "<" else ((0, 0), end))
            sel = sel + (body.text_between(*sel),)
            if mode != "<":
                given = f"{self.w.folder}/given"
                write(given, sel[2] if sel[2][-1:] in ("", "\n") else sel[2] + "\n")
        out = f"{self.w.folder}/shown {len(self.jobs)}-{time.ticks_ms()}"
        try:
            after, pids = planpi.shell(line, folder, out, given)
        except (OSError, ValueError) as e:
            self.say("Commands don't run in a space" if getattr(e, "errno", 0) == 13 else f"Cannot run it: {e}")
            return
        finally:
            if given:
                planpi.take(given)
        pane = None
        if mode not in ("|", "<") and after == folder:
            pane = self.output(folder)
            pane.body.append(("" if pane.body.lines[-1] == "" else "\n") + "$ " + text + "\n")
            self.see(pane)
            pane.body.to_end()
            pane.touch()
        self.jobs.append(Job(line, pids, out, pane, mode, source, sel))
        if after != folder:                     # cd
            self.show(after, None, None, source)

    def end(self, job):
        job.stop()
        self.jobs.remove(job)
        try:
            os.remove(job.out)
        except OSError:
            pass

    def look(self):
        """What the commands have shown since the last time."""
        for job in list(self.jobs):
            done = not job.running()            # first, so that nothing comes after the last look
            text = job.read(done)
            if job.at > TOO_MUCH and not done:
                job.stop()
                text += "\n(stopped: it shows too much)\n"
            if job.mode in ("|", "<"):
                job.text += text
            elif text and job.pane:
                job.pane.body.append(text)
                job.pane.touch()
            if done:
                self.end(job)
                if job.mode in ("|", "<"):
                    self.fill_in(job)

    def fill_in(self, job):
        """Puts what a command has shown into the text."""
        start, end, before = job.sel
        body, text = job.source.body, job.text
        failed = any(planpi.wait(pid) for pid in job.pids) or not job.pids and (job.mode == "|" or text.startswith("unknown command"))
        try:
            same = not job.source.gone and body.text_between(start, end) == before
        except IndexError:
            same = False
        if failed or not same:
            pane = self.output(job.source.folder())
            pane.body.append(f"$ {job.mode}{job.line}\n{text}" + ("" if failed else "(the text has changed meanwhile)\n"))
            pane.touch()
            self.see(pane)
            return
        if text[-1:] == "\n" and before[-1:] != "\n":
            text = text[:-1]
        body.group += 1
        body.typing = False
        body.anchor = None
        body.go(end)
        body.anchor = start
        body.insert_text(text)
        body.anchor = start
        body.show_cursor()
        job.source.touch()

    # ---- the mouse and the keyboard ----
    def pane_of(self, text):
        return next((p for p in self.panes() if text in (p.bar, p.body)), None)

    def find_part(self, name):
        """(text, pane, column) of a part."""
        if name == "bar":
            return self.bar, None, None
        for column in self.columns:
            if name == column.id:
                return column.bar, None, column
            for pane in column.panes:
                if name == pane.id + "/bar":
                    return pane.bar, pane, column
                if name == pane.id + "/text":
                    return pane.body, pane, column
        return None, None, None

    def set_focus(self, text):
        self.focus = text
        self.w.set(focus=text.part.folder[len(self.w.folder) + 1:])

    def act(self, text, place, pane, column):
        """A place was clicked with the middle button, or the like."""
        y, x = place
        line = text.lines[y]
        sel = text.selection()
        folder = pane.folder() if pane else self.folder
        if sel and sel[0] <= place <= sel[1]:   # all that is marked
            if sel[0][0] != sel[1][0]:
                self.say("Only within one line")
                return
            chosen = text.text_between(*sel).strip()
            if chosen:
                self.do(chosen, pane, column)
            return
        if pane and text is pane.bar and x <= len(text.wanted()):
            name = text.wanted()
            if pane.kind == "output":
                name = folder
            elif "/" in name[x:-1]:
                name = name[:name.index("/", x) + 1]        # the folder that was clicked
            path = os.path.normpath(os.path.join(folder, name))
            if os.path.exists(path):
                self.show(path, None, None, pane)
            else:
                self.say(f"There is no {path} yet: Save makes it")
            return
        if isinstance(text, Bar):
            for m in PHRASE.finditer(line):
                if m.start() <= x <= m.end():
                    self.do(m[0], pane, column)
                    return
            return
        if pane.kind == "folder":               # the line is a name, whatever is in it
            path = os.path.join(folder, line)
            if line and os.path.exists(path):
                if os.path.isdir(path) or not self.open(f'"{path}"', 1, pane, folder):
                    self.show(path, None, None, pane)
                return
        word = next((m[0] for m in NAME.finditer(line) if m.start() <= x <= m.end()), "")
        own = self.own(word)
        if own and self.command(own[0], "", pane, column):
            return
        if word and is_command(word, folder):
            self.run(word, pane)
        elif self.open(line, x, pane, folder):
            pass
        elif word:
            word = word.strip(".:!")
            text.anchor = None
            text.go((y, min(x + len(word), len(line))))
            text.find(word)                     # where it is used next
            text.show_cursor()

    def press(self, text, pane, column, x, y):
        self.set_focus(text)
        self.grab = None
        if isinstance(text, Bar) and x < 24 and (pane or column):
            self.grab = pane or column, x, y
            return
        self.pointer.press(text, x, y)

    def drag(self, text, x, y):
        if not self.grab:
            self.pointer.drag(text, x, y)

    def release(self, x, y):
        """Something was dragged by its square."""
        if not self.grab:
            return
        (what, x0, y0), self.grab = self.grab, None
        moved = abs(x - x0) > 5 or abs(y - y0) > 5
        if isinstance(what, Pane):
            if moved:
                self.move(what, what.shape[0] + x, what.shape[1] + y)
            else:
                self.grow(what)
        elif moved and what is not self.columns[0]:
            before = self.columns[self.columns.index(what) - 1]
            to = max(before.x + 100, min(what.x + x - x0, what.x + what.width - 100))
            before.width = to - before.x
            what.x, what.width = to, what.x + what.width - to

    def key(self, k):
        text = self.focus
        pane = self.pane_of(text)
        if k == 10 and isinstance(text, Bar):
            column = next((c for c in self.columns if c.bar is text), None)
            self.act(text, (0, text.x), pane, column)
        elif k == ctrl("S") and pane:
            pane.save()
        elif k == ctrl("F") and pane:
            self.find(pane)
        elif k == ctrl("N") and pane:
            self.find(pane, pane.body.last_search)
        elif k == ctrl("G") and pane:
            answer = dialog("Go to", f"Line, 1 to {len(pane.body.lines)}:", ("Go", "Cancel"), "")
            if answer and answer.strip().isdigit():
                pane.body.go_to(int(answer))
        else:
            text.handle(k)
            if isinstance(text, Body):
                text.show_cursor()

    def event(self, e):
        if e.kind == "key":
            text = self.focus
            self.key(e.values[0])
        elif e.kind == "resize":
            self.resize(*e.values)
            return
        else:
            text, pane, column = self.find_part(e.name)
            if not text:
                return
            if e.kind == "act":
                self.act(text, text.place(*e.values), pane, column)
            elif e.kind == "menu":
                self.set_focus(text)
                self.edit(text, MENU.split("|")[e.values[0]])
                if isinstance(text, Body):
                    text.show_cursor()
            elif e.kind == "press":
                self.press(text, pane, column, *e.values)
            elif e.kind == "drag":
                self.drag(text, *e.values)
                if isinstance(text, Body) and not self.grab:
                    text.show_cursor()
            elif e.kind == "release":
                self.release(*e.values)
            elif e.kind == "wheel" and isinstance(text, Body):
                text.top = text.step(text.top, e.values[0] * 3)
        if text.message:
            self.say(text.message)
            text.message = ""
        pane = self.pane_of(text)
        if pane and e.kind != "wheel":
            pane.touch()

    def exit(self):
        if self.may_leave(self.panes()):
            for job in list(self.jobs):
                self.end(job)
            self.w.close()

    def draw(self):
        self.arrange()
        self.bar.draw(self.focus, square=False)
        for column in self.columns:
            column.bar.draw(self.focus)
            for pane in column.panes:
                pane.draw()
        if self.said != self.shown:
            self.shown = self.said
            self.message.text = self.said[:38]

    def loop(self):
        looked = time.ticks_ms()
        self.draw()
        while True:
            seen = planpi.changes(self.w.folder)
            if not seen:
                for job in list(self.jobs):
                    self.end(job)
                return                          # it is closed
            events = self.w.poll()
            if any(e.kind in ("press", "act", "key") for e in events):
                self.say("")
            for e in events:                    # all of them, and then draw once
                try:
                    if e.kind == "close":
                        self.exit()
                    else:
                        self.event(e)
                except MemoryError:
                    self.say("Out of memory: that is too large")
                if not os.path.exists(self.w.folder):
                    break
            else:
                self.look()
                for pane in self.panes():
                    pane.listen()
                if planpi.changes(self.w.folder + "/do"):
                    for line in (planpi.take(self.w.folder + "/do") or "").split("\n"):
                        if line.strip():
                            self.do(line.strip())
                if not events and time.ticks_diff(time.ticks_ms(), looked) > 900:
                    looked = time.ticks_ms()
                    for pane in self.panes():
                        pane.look()
                for pane in self.panes():
                    pane.tell()
                if os.path.exists(self.w.folder):
                    self.draw()
                    if not events:
                        waits = any(p.due is not None for p in self.panes())
                        planpi.wait_change(self.w.folder, seen, 0.15 if self.jobs else 0.3 if waits else 1)


def screen_size():
    """The size of the screen that the settings say."""
    size = settings.load().get("screen", "1024x768").lower().split("x")
    return (int(size[0]), int(size[1])) if len(size) == 2 and size[0].strip().isdigit() and size[1].strip().isdigit() else (1024, 768)


if __name__ == "__main__":
    if "--help" in sys.argv:
        sys.exit(print(__doc__))
    Acme(sys.argv[1:]).loop()
