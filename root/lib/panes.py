"""Text in a window where words can be clicked: what /apps/acme.py and /apps/term9.py have in common."""
import os
import re
import time

from editing import INKS, Text, cell, character, shown
from window import change

COMMANDS = set("echo uptime mem ps kill ls pwd cd mkdir cat write rm history sync help python".split())     # and what is in /bin
PHRASE = re.compile(r"\S+(?: \S+)*")
NAME = re.compile(r"[^\s\"'<>|*?;,()\[\]{}]+")
LINES = 5000                                    # how much a text keeps to which programs add more and more


def decode(data):
    """The text, and the bytes at the end that are only a part of a character."""
    for cut in range(min(4, len(data) + 1)):
        try:
            return data[:len(data) - cut].decode(), data[len(data) - cut:]
        except UnicodeError:
            pass
    return "".join(chr(b) if b < 128 else "\ufffd" for b in data), b""


def quoted(name):
    """A name as a part of a command, whatever characters are in it."""
    if not re.search(r"[^\w./+-]", name):
        return name
    return f"'{name}'" if "'" not in name else '"' + name.replace('"', "\"'\"'\"") + '"'


def is_command(text, folder):
    """Whether the shell would run a text that somebody has pointed at."""
    text = text.strip()
    if text[:1] in ("|", "<", ">"):
        text = text[1:].strip()
    word = text.split(" ")[0]
    if not word:
        return False
    if word.endswith(".py"):                # alone, it is a file to look at
        return " " in text and os.path.isfile(os.path.join(folder, word))
    return word in COMMANDS or "/" not in word and os.path.isfile(f"/bin/{word}.py")


class Body(Text):
    """A text in a page. Long lines go on in the next row."""

    marked = "#E6E08C"                          # behind what is selected

    def __init__(self, part, text=""):
        super().__init__(text)
        self.part = part
        self.top = 0, 0                         # the first line, and which of its rows
        self.rows, self.columns = 1, 8
        self.broken = {}
        self.layout = [(0, 0)]                  # the line and row of a line for each row that is shown
        self.drawn = None

    def resize(self, width, height):
        self.columns, self.rows = max(8, (width - 16) // 8), max(1, (height - 6) // 16)

    def breaks(self, y):
        """Where each row of a line starts, on the screen: after a space, if there is one."""
        line, wide = self.lines[y], self.columns
        if len(line) <= wide and "\t" not in line:
            return [0]
        if (line, wide) not in self.broken:
            text, start, out = shown(line), 0, [0]
            total, base, piece = len(text), 0, text[:4000]
            while total - start > wide:
                if start - base + wide >= 4000:     # far into a long string takes a while: do it seldom
                    base, piece = start, text[start:start + 4000]
                at = start - base
                cut = piece.rfind(" ", at + 1, at + wide + 1) + 1
                start = base + cut if cut > at + 1 else start + wide
                out.append(start)
            if len(self.broken) > 500:
                self.broken.clear()
            self.broken[line, wide] = out
        return self.broken[line, wide]

    def rows_of(self, y):
        return len(self.breaks(y))

    def step(self, place, n):
        """n rows further down, or up."""
        y, row = min(place[0], len(self.lines) - 1), place[1]
        row = min(row, self.rows_of(y) - 1)
        while n > 0:
            left = self.rows_of(y) - 1 - row
            if n <= left:
                return y, row + n
            if y + 1 == len(self.lines):
                return y, row + left
            n -= left + 1
            y, row = y + 1, 0
        while n < 0:
            if -n <= row:
                return y, row + n
            if y == 0:
                return 0, 0
            n += row + 1
            y -= 1
            row = self.rows_of(y) - 1
        return y, row

    def cursor_row(self):
        column = cell(self.lines[self.y], self.x)
        return self.y, sum(start <= column for start in self.breaks(self.y)) - 1

    def show_cursor(self):
        here = self.cursor_row()
        if here < self.top:
            self.top = here
        elif here > self.step(self.top, self.rows - 1):
            self.top = self.step(here, 1 - self.rows)

    def at_end(self):
        return self.step(self.top, self.rows) == (len(self.lines) - 1, self.rows_of(len(self.lines) - 1) - 1)

    def to_end(self):
        self.go((len(self.lines) - 1, len(self.lines[-1])))
        self.show_cursor()

    def go_to(self, number):
        """To a line; if it wasn't to be seen, it is in the upper half then."""
        y = max(1, min(number, len(self.lines))) - 1
        self.anchor = None
        self.go((y, 0))
        if not self.top <= (y, 0) <= self.step(self.top, self.rows - 1):
            self.top = self.step((y, 0), -(self.rows // 3))

    def place(self, x, y):
        row = (y - 4) // 16
        if row < 0:
            line, part = self.step(self.top, -1)
        elif row >= len(self.layout):
            line, part = self.step(self.layout[-1], 1 if row >= self.rows else 0)
            if row < self.rows:
                return line, len(self.lines[line])
        else:
            line, part = self.layout[row]
        text = self.lines[line]
        starts = self.breaks(line)
        column = starts[part] + min(max(0, (x - 4 + 3) // 8), self.columns)
        if part + 1 < len(starts):
            column = min(column, starts[part + 1] - 1)
        return line, character(text, column)

    def replace_all(self, text):
        """Another text, which can be undone."""
        self.group += 1
        top = self.top
        y, x = self.y, self.x
        self.select_all()
        self.insert_text(text)
        y = min(y, len(self.lines) - 1)
        self.go((y, min(x, len(self.lines[y]))))
        self.top = self.step(top, 0)

    def append(self, text):
        """More at the end, without moving what is seen unless that is the end."""
        follow = self.at_end() and self.anchor is None
        self.insert_at((len(self.lines) - 1, len(self.lines[-1])), text)
        extra = len(self.lines) - LINES
        if extra > LINES // 5:
            del self.lines[:extra]
            self.quotes = [""]
            self.undos, self.redos, self.anchor = [], [], None
            self.y = max(0, self.y - extra)
            self.x = min(self.x, len(self.lines[self.y]))
            self.top = max(0, self.top[0] - extra), 0
        if follow:
            self.to_end()

    def draw(self):
        rows, inks, shades, layout = [], [], [], []
        sel, cursor = self.selection(), None
        y, part = self.step(self.top, 0)
        self.top = y, part
        at = self.cursor_row()
        while len(rows) < self.rows and y < len(self.lines):
            line = self.lines[y]
            text, spans, starts = shown(line), self.spans(y), self.breaks(y)
            spans = [(cell(line, a), cell(line, b), shade) for a, b, shade in spans]
            if sel and sel[0][0] <= y <= sel[1][0]:
                a = cell(line, sel[0][1]) if y == sel[0][0] else 0
                b = cell(line, sel[1][1]) if y == sel[1][0] else len(text) + 1
            else:
                a = b = 0
            while part < len(starts) and len(rows) < self.rows:
                row, start = len(rows), starts[part]
                wide = min(starts[part + 1] - start, self.columns) if part + 1 < len(starts) else self.columns
                rows.append(text[start:start + wide])
                layout.append((y, part))
                for first, last, shade in spans:
                    if first < start + wide and last > start:
                        inks.append(f"{row} {max(first - start, 0)} {min(last - start, wide)} {INKS[shade]}")
                if a < start + wide and b > start:
                    shades.append(f"{row} {max(a - start, 0)} {min(b - start, wide)} {self.marked}")
                if (y, part) == at:
                    cursor = f"{row} {cell(line, self.x) - start}"
                part += 1
            y, part = y + 1, 0
        self.layout = layout
        now = "\n".join(rows), ", ".join(inks), ", ".join(shades), cursor, f"{self.top[0]} {y - self.top[0]} {len(self.lines)}"
        if now != self.drawn:
            self.drawn = now
            change(self.part.folder, now[0], inks=now[1], shades=now[2], cursor=now[3], scroll=now[4])


class Pointer:
    """Marks text with the mouse, in any of several texts that have place(x, y)."""

    def __init__(self):
        self.last = 0, None, None

    def press(self, text, x, y):
        place = text.place(x, y)
        now, (then, before, where) = time.ticks_ms(), self.last
        text.typing = False
        text.anchor = None
        text.go(place)
        if before == place and where is text and time.ticks_diff(now, then) < 500:      # a double click: the word
            line, (y, x) = text.lines[place[0]], place
            start = end = x
            while start and (line[start - 1].isalnum() or line[start - 1] == "_"):
                start -= 1
            while end < len(line) and (line[end].isalnum() or line[end] == "_"):
                end += 1
            text.anchor = y, start
            text.go((y, end))
            place = None
        self.last = now, place, text

    def drag(self, text, x, y):
        if not self.last[1] or self.last[2] is not text:
            return
        place = text.place(x, y)
        if place != (text.y, text.x):
            if text.anchor is None:
                text.anchor = text.y, text.x
            text.go(place)
