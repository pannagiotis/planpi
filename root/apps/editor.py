"""editor [file [line]]: a text editor in a window. Python, HTML, CSS, JavaScript and PHP are shown in colors."""
import os
import sys
import time

import admin
import planpi
from choosing import choose
from editing import INKS, Text, cell, character, ctrl, language, shown
from saving import failure, stamp
from window import Window, change, dialog

SELECTED, NUMBERS = "#BBD6FB", "#A0A8B4"


BUTTONS = "New", "Open", "Save", "Save as", "Undo", "Redo", "Find", "Go to"
MENU = "Cut", "Copy", "Paste", "Select all", "Undo", "Redo", "Debug"


class Editor(Text):
    # /apps/debugger.py is an Editor with more around the text
    title, buttons, menu, shape = "Editor", BUTTONS, MENU, (660, 500)
    widths, before_name = {}, ""
    right, below = 0, 22                        # what is kept free beside the text

    def __init__(self, path, line=None):
        super().__init__()
        self.path = path                        # None: it has no name yet
        self.top = self.left = 0                # first visible line and column
        self.seen = None                        # its stamp() when it was read or written
        self.newline = "\n"
        self.drawn = None
        self.last_press = 0, None
        self.w = None
        if path:
            self.read(path)
        self.w = Window(self.title, width=self.shape[0], height=self.shape[1])
        x = 8
        for name in self.buttons:
            width = self.widths.get(name, len(name) * 8 + 16)
            self.w.add("button", name, x=x, y=6, width=width)
            x += width + 4
        self.page = self.w.add("page", "text", x=0, y=38, width=-self.right, height=-self.below, menu="|".join(self.menu))
        self.rows, self.columns = self.size()
        self.go_to(line)
        self.status = self.w.add("text", "status", x=8, y=-19, width=-16, height=16, color="grey")
        self.draw()

    # ---- files ----
    def read(self, path):
        """Takes the text of a file; returns whether that was possible."""
        text = ""
        self.seen = stamp(path)
        try:
            with open(path) as f:
                text = f.read()
            self.message = ""
        except FileNotFoundError:
            self.message = "New file"
        except UnicodeError:
            dialog("Editor", f"{path} is not a UTF-8 text.")
            return False
        except OSError as e:
            dialog("Editor", f"Cannot open {path}: {'it is a folder' if e.errno == 21 else e}")
            return False
        self.newline = "\r\n" if "\r\n" in text and text.count("\r\n") == text.count("\n") else "\n"
        super().__init__(text.replace("\r\n", "\n") if self.newline == "\r\n" else text)
        self.top = self.left = 0
        self.path = path
        self.highlighting = language(path)
        return True

    def save(self, new_name=False):
        """Returns whether the text is in the file now."""
        path, chosen = self.path, new_name or not self.path
        if chosen:
            path = choose("Save as", "Save", os.path.dirname(path) if path else None, save=os.path.basename(path) if path else "text.txt")
            if not path:
                return False
        if os.path.isdir(path) or not os.path.isdir(os.path.dirname(path)):
            dialog("Editor", f"{path} is a folder." if os.path.isdir(path) else f"There is no folder {os.path.dirname(path)}.")
            return False
        now = stamp(path)
        if now and not chosen and now != self.seen:
            if dialog("Editor", f"{path} was changed by another program.\nReplace it?", ("Replace", "Cancel")) != "Replace":
                return False
        try:
            admin.write(path, self.newline.join(self.lines))
        except PermissionError as e:
            dialog("Editor", f"{path} was not changed:\n{e}.")
            return False
        except OSError as e:
            dialog("Editor", failure(path, e) + ".")
            return False
        self.seen = stamp(path)
        self.path = path
        self.highlighting = language(path)
        self.quotes = [""]
        self.changed = False
        self.message = "Saved"
        return True

    def may_leave(self):
        """Whether the text can go: it is saved, or not wanted."""
        if not self.changed:
            return True
        name = os.path.basename(self.path) if self.path else "the new text"
        answer = dialog("Editor", f"Save the changes to {name}?", ("Save", "Don't save", "Cancel"))
        return answer == "Don't save" or answer == "Save" and self.save()

    def new(self):
        if self.may_leave():
            super().__init__()
            self.path = self.seen = None
            self.newline = "\n"
            self.top = self.left = 0

    def open(self):
        if self.may_leave():
            path = choose("Open", folder=os.path.dirname(self.path) if self.path else None)
            if path:
                self.read(path)

    # ---- questions ----
    def ask_find(self):
        sel = self.selection()
        start = self.text_between(*sel) if sel and sel[0][0] == sel[1][0] else self.last_search
        what = dialog("Find", "Text (Ctrl-N finds the next one):", ("Find", "Cancel"), start)
        if what:
            self.find(what)

    def find_next(self):
        if self.last_search:
            self.find(self.last_search)
        else:
            self.ask_find()

    def ask_line(self):
        answer = dialog("Go to", f"Line, 1 to {len(self.lines)}:", ("Go", "Cancel"), "")
        self.go_to(answer)

    def go_to(self, line):
        """To a line, given as text; if it wasn't to be seen, it is in the middle then."""
        if line and line.strip().isdigit():
            y = max(1, min(int(line), len(self.lines))) - 1
            self.anchor = None
            self.go((y, 0))
            if not self.top <= y < self.top + self.rows:
                self.top = max(0, y - self.rows // 2)

    def debug(self):
        if self.path and self.path.endswith(".py"):
            planpi.spawn("/apps/debugger.py", self.path, str(self.y + 1))
        else:
            self.message = "Only a Python program can be debugged"

    # ---- drawing ----
    def front(self, y, width):
        """What stands before line y."""
        return f"{y + 1:{width - 2}}  "

    def decorate(self, row, y, inks, shades):
        """More colors for line y, before those of its text."""

    def margin(self):
        return max(len(str(len(self.lines))), 3) + 2        # the line numbers

    def size(self):
        """Rows and columns of text that fit."""
        width, height = self.w.size()
        return max(1, (height - 38 - self.below - 8) // 16), max(8, (width - self.right - 16) // 8 - self.margin())

    def show_cursor(self):
        self.top = max(min(self.top, self.y), self.y - self.rows + 1)
        x = cell(self.lines[self.y], self.x)
        if x < self.left:
            self.left = max(0, x - 10)
        elif x >= self.left + self.columns:
            self.left = x - self.columns + 10

    def draw(self, follow=True):
        self.rows, self.columns = self.size()
        if follow:
            self.show_cursor()
        margin, left, columns = self.margin(), self.left, self.columns
        sel = self.selection()
        rows, inks, shades = [], [], []
        for row, y in enumerate(range(self.top, min(self.top + self.rows, len(self.lines)))):
            line = self.lines[y]
            rows.append(self.front(y, margin) + shown(line)[left:left + columns])
            inks.append(f"{row} 0 {margin - 2} {NUMBERS}")
            self.decorate(row, y, inks, shades)
            for start, end, shade in self.spans(y):
                a, b = cell(line, start) - left, min(cell(line, end) - left, columns)
                if a < b and b > 0:
                    inks.append(f"{row} {max(a, 0) + margin} {b + margin} {INKS[shade]}")
            if sel and sel[0][0] <= y <= sel[1][0]:
                a = cell(line, sel[0][1]) if y == sel[0][0] else 0
                b = cell(line, sel[1][1]) if y == sel[1][0] else cell(line, len(line)) + 1
                a, b = max(a - left, 0), min(b - left, columns)
                if a < b:
                    shades.append(f"{row} {a + margin} {b + margin} {SELECTED}")
        y, x = self.y - self.top, cell(self.lines[self.y], self.x) - left
        cursor = f"{y} {x + margin}" if 0 <= y < self.rows and 0 <= x <= columns else None
        name = self.path or "New text"
        if name.startswith("/tmp/server-files/"):   # /apps/FTP.py watches this copy, and sends what is saved
            name = os.path.basename(name) + " (on the server)"
        now = ("\n".join(rows), ", ".join(inks), ", ".join(shades), cursor, f"{self.top} {self.rows} {len(self.lines)}")
        info = (("* " if self.changed else "") + self.before_name + name, f"line {self.y + 1}, column {self.x + 1}"
                + ("   " + self.highlighting if self.highlighting else "") + ("   not saved" if self.changed else "")
                + (f"   {self.message}" if self.message else ""))
        if (now, info) == self.drawn:
            return
        change(self.page.folder, now[0], inks=now[1], shades=now[2], cursor=now[3], scroll=now[4])
        if not self.drawn or self.drawn[1] != info:
            self.w.set(title=info[0], file=self.path)
            self.status.text = info[1]
        self.drawn = now, info

    # ---- the mouse ----
    def place(self, x, y):
        y = max(0, min(self.top + (y - 4) // 16, len(self.lines) - 1))
        return y, character(self.lines[y], max(0, (x - 4 + 3) // 8 - self.margin() + self.left))

    def press(self, x, y):
        place = self.place(x, y)
        now, (then, before) = time.ticks_ms(), self.last_press
        self.typing = False
        self.anchor = None
        self.go(place)
        if before == place and time.ticks_diff(now, then) < 500:        # a double click: the word
            line, (y, x) = self.lines[place[0]], place
            start = end = x
            while start and (line[start - 1].isalnum() or line[start - 1] == "_"):
                start -= 1
            while end < len(line) and (line[end].isalnum() or line[end] == "_"):
                end += 1
            self.anchor = y, start
            self.go((y, end))
            place = None
        self.last_press = now, place

    def drag(self, x, y):
        place = self.place(x, y)
        if place != (self.y, self.x) and self.last_press[1]:
            if self.anchor is None:
                self.anchor = self.y, self.x
            self.go(place)

    def scroll(self, lines):
        self.top = max(0, min(self.top + lines, len(self.lines) - 1))

    # ---- everything together ----
    actions = {
        "New": new, "Open": open, "Save": save, "Save as": lambda self: self.save(True),
        "Undo": lambda self: self.handle(ctrl("Z")), "Redo": lambda self: self.handle(ctrl("Y")), "Find": ask_find, "Go to": ask_line,
        "Cut": lambda self: self.handle(ctrl("X")), "Copy": lambda self: self.handle(ctrl("C")),
        "Paste": lambda self: self.handle(ctrl("V")), "Select all": lambda self: self.handle(ctrl("A")), "Debug": debug,
    }
    commands = dict(Text.commands)
    commands.update({ctrl("S"): save, ctrl("O"): open, ctrl("F"): ask_find, ctrl("N"): find_next, ctrl("G"): ask_line})

    def event(self, e):
        """Returns whether the cursor should be visible afterwards."""
        if e.kind == "key":
            self.handle(e.values[0])
        elif e.kind in ("click", "menu"):
            self.message = ""
            self.actions[self.menu[e.values[0]] if e.kind == "menu" else e.name](self)
        elif e.kind == "again":                     # the user has pointed at a line of this file somewhere
            self.go_to(e.name)
        elif e.kind == "press":
            self.message = ""
            self.press(*e.values)
        elif e.kind == "drag":
            self.drag(*e.values)
        elif e.kind == "wheel":
            self.scroll(e.values[0] * 3)
            return False
        else:
            return False
        return True

    def run(self):
        while True:
            seen = planpi.changes(self.w.folder)
            if not seen:
                return                          # somebody deleted the window
            events = self.w.poll()
            follow = False
            for e in events:                    # all of them, and then draw once
                if e.kind == "close":
                    if self.may_leave():
                        self.w.close()
                        return
                    continue
                try:
                    if self.event(e):
                        follow = True
                    elif e.kind == "wheel":
                        follow = False
                except MemoryError:
                    self.message = "Out of memory: that change is too large"
            self.draw(follow)
            if not events:
                planpi.wait_change(self.w.folder, seen)


if __name__ == "__main__":
    if "--help" in sys.argv:
        sys.exit(print(__doc__))
    Editor(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else None, sys.argv[2] if len(sys.argv) > 2 else None).run()
