"""Editing text: the lines, cursor, selection, undo, clipboard and highlighting (Python here, the web's languages in webcolors.py)
that /bin/edit.py and /apps/editor.py have in common. They add the screen and the files."""
import re

import planpi
from planpi import UP, DOWN, LEFT, RIGHT, HOME, END, PAGE_UP, PAGE_DOWN, DELETE, SHIFT, CTRL
from planpi import GREY, DARK_GREY, GREEN, CYAN, RED, PINK, YELLOW, WHITE

CLIPBOARD = "/clipboard"        # a file, so that it is shared by all programs


def ctrl(letter):
    return ord(letter) - 64


def visible(char):
    """Whether a character has a picture of its own; a tab hasn't."""
    return char >= " " and not "\x7f" <= char < "\xa0"


# ---- on paper: in windows, a tab goes on to the next multiple of 4 ----
INKS = {DARK_GREY: "#7C8590", GREEN: "#1E7B34", PINK: "#A23B9E", CYAN: "#0B7285", RED: "#C4501B",
        YELLOW: "#1F54C4", WHITE: "#8A5A00"}        # the console's colors, for white paper
TAB = 4


def cell(line, x):
    """The column on the screen of character x: tabs go on to the next multiple of 4."""
    if "\t" not in line:
        return x
    column = 0
    for char in line[:x]:
        column += TAB - column % TAB if char == "\t" else 1
    return column


def character(line, column):
    """The character at a column on the screen."""
    if "\t" not in line:
        return max(0, min(column, len(line)))
    for x in range(len(line)):
        if cell(line, x + 1) > column:
            return x
    return len(line)


def shown(line):
    """The line as it is shown."""
    if line.isprintable():
        return line
    out = ""
    for char in line:
        out += " " * (TAB - len(out) % TAB) if char == "\t" else char if visible(char) else "\ufffd"
    return out


# ---- highlighting ----
LANGUAGES = {"Python": (".py",), "HTML": (".html", ".htm", ".xhtml", ".xml", ".svg"), "CSS": (".css",), "JavaScript": (".js", ".mjs", ".cjs", ".json"),
             "PHP": (".php", ".phtml")}


def language(path):
    """What a file is written in, by its name; "" if there are no colors for it."""
    for name, ends in LANGUAGES.items():
        if path and path.lower().endswith(ends):
            return name
    return ""


KEYWORDS = set("""and as assert async await break case class continue def del elif else except finally for from
    global if import in is lambda match nonlocal not or pass raise return try while with yield""".split())
CONSTANTS = {"None", "True", "False", "self", "cls"}
BUILTINS = {name for name in dir(__import__("builtins")) if name[0] != "_"}

TOKEN = re.compile(r"""(?P<comment>\#.*)
    |(?P<string>[rRbBuUfF]{0,2}(?:\"\"\"|'''|"(?:[^"\\]|\\.)*(?:"|\\?$)|'(?:[^'\\]|\\.)*(?:'|\\?$)))
    |(?P<number>(?:\d|\.\d)[\w.]*)
    |(?P<name>[^\W\d]\w*)
    |(?P<decorator>^\s*@[\w.]+)""", re.VERBOSE)


def close_quote(line, quote, start):
    """The position just after the closing triple quote, or -1."""
    while True:
        i = line.find(quote, start)
        if i < 0:
            return -1
        slashes = 0
        while i - slashes > start and line[i - slashes - 1] == "\\":
            slashes += 1
        if slashes % 2 == 0:
            return i + 3
        start = i + 1


def scan(line, quote):
    """Colors one line that starts inside the triple quote `quote` ("" for none).

    Returns [(start, end, color)] and the quote the next line starts in."""
    spans = []
    i = 0
    if quote:
        i = close_quote(line, quote, 0)
        if i < 0:
            return [(0, len(line), GREEN)], quote
        spans.append((0, i, GREEN))
    after = ""                                  # the word before this one
    while m := TOKEN.search(line, i):
        start, i = m.span()
        kind, text = m.lastgroup, m.group()
        color = GREY
        if kind == "comment":
            color = DARK_GREY
        elif kind == "string":
            color = GREEN
            if text[-3:] in ('"""', "'''") and len(text) <= 5:
                end = close_quote(line, text[-3:], i)
                if end < 0:
                    spans.append((start, len(line), GREEN))
                    return spans, text[-3:]
                i = end
        elif kind == "number":
            color = PINK
        elif kind == "decorator":
            color = CYAN
        elif start and line[start - 1] == ".":
            color = WHITE if line[i:i + 1] == "(" else GREY
        elif text in ("match", "case") and not (line[:start].strip() == "" and line.rstrip().endswith(":")):
            color = GREY                        # an ordinary name here
        elif text in KEYWORDS:
            color = YELLOW
        elif text in CONSTANTS:
            color = PINK
        elif after in ("def", "class"):
            color = WHITE
        elif text in BUILTINS:
            color = CYAN if text[0].islower() else RED
        elif line[i:i + 1] == "(":
            color = WHITE
        after = text
        if color != GREY:
            spans.append((start, i, color))
    return spans, ""


class Text:
    """A text being edited. handle(key) does what a key means; commands adds more keys."""

    def __init__(self, text=""):
        self.lines = text.split("\n")
        self.x = self.y = 0                     # the cursor
        self.want = 0                           # column to return to when moving up and down
        self.anchor = None                      # (line, column) where the selection starts
        self.rows = 20                          # how far Page Up and Page Down go
        self.changed = False
        self.typing = False                     # was the last key an ordinary character?
        self.message = ""
        self.last_search = ""
        self.undos = []                         # [group, inserted?, start, end, text]
        self.redos = []
        self.group = 0                          # changes of the same group are undone together
        self.highlighting = ""                  # the language
        self.quotes = [""]                      # the triple quote that each line starts in; or a state of webcolors.py
        self.scanned = {}

    def selection(self):
        """((line, column), (line, column)) in order, or None."""
        here = (self.y, self.x)
        if self.anchor is None or self.anchor == here:
            return None
        return (self.anchor, here) if self.anchor < here else (here, self.anchor)

    # ---- colors ----
    def spans(self, y):
        """[(start, end, color)] of line y; what isn't in it is ordinary text."""
        if not self.highlighting:
            return []
        while len(self.quotes) <= y:
            known = len(self.quotes) - 1
            self.quotes.append(self.next_quote(self.lines[known], self.quotes[known]))
        key = self.lines[y], self.quotes[y], self.highlighting
        if key not in self.scanned:             # moving the cursor needs the same lines again
            if len(self.scanned) > 500:
                self.scanned.clear()
            if self.highlighting == "Python":
                self.scanned[key] = scan(*key[:2])[0]
            else:
                import webcolors
                self.scanned[key] = webcolors.scan(*key)[0]
        return self.scanned[key]

    def line_colors(self, y):
        """A color for each character of line y."""
        colors = bytearray([GREY]) * len(self.lines[y])
        for start, end, color in self.spans(y):
            colors[start:end] = bytes([color]) * (end - start)
        return colors

    def next_quote(self, line, quote):
        if self.highlighting != "Python":
            import webcolors
            return webcolors.after(line, quote, self.highlighting)
        # Most lines have no triple quotes, which is quick to check.
        if '"""' in line or "'''" in line:
            return scan(line, quote)[1]
        return quote

    # ---- changing the text ----
    def text_between(self, start, end):
        (y1, x1), (y2, x2) = start, end
        if y1 == y2:
            return self.lines[y1][x1:x2]
        return "\n".join([self.lines[y1][x1:]] + self.lines[y1 + 1:y2] + [self.lines[y2][:x2]])

    def insert_at(self, start, text):
        y, x = start
        line = self.lines[y]
        new = (line[:x] + text).split("\n")
        end = (y + len(new) - 1, len(new[-1]))
        new[-1] += line[x:]
        self.lines[y:y + 1] = new
        del self.quotes[y + 1:]
        return end

    def delete_at(self, start, end):
        (y1, x1), (y2, x2) = start, end
        self.lines[y1:y2 + 1] = [self.lines[y1][:x1] + self.lines[y2][x2:]]
        del self.quotes[y1 + 1:]

    def record(self, inserted, start, end, text):
        self.undos.append([self.group, inserted, start, end, text])
        if len(self.undos) > 2000:
            del self.undos[:1000]
        self.redos.clear()
        self.changed = True

    def go(self, place):
        self.y, self.x = place
        self.want = self.x

    def delete_range(self, start, end):
        text = self.text_between(start, end)
        self.delete_at(start, end)
        self.record(False, start, end, text)
        self.go(start)

    def delete_selection(self):
        if sel := self.selection():
            self.delete_range(*sel)
        self.anchor = None

    def insert_text(self, text):
        self.delete_selection()
        if text:
            start = (self.y, self.x)
            end = self.insert_at(start, text)
            self.record(True, start, end, text)
            self.go(end)

    def type_char(self, char):
        # Characters typed in a row become one change, so undo doesn't go letter by letter.
        if self.typing and self.anchor is None and self.undos:
            last = self.undos[-1]
            if last[1] and last[3] == (self.y, self.x) and len(last[4]) < 40:
                last[3] = self.insert_at(last[3], char)
                last[4] += char
                self.go(last[3])
                return
        self.insert_text(char)
        self.typing = True

    def new_line(self):
        indent = ""
        # Keep the indentation, unless the text is being pasted by a terminal.
        if self.highlighting and not self.pasting():
            before = self.lines[self.y][:self.x]
            indent = before[:len(before) - len(before.lstrip(" \t"))]
            if before.rstrip().endswith(":" if self.highlighting == "Python" else ("{", "[", "(")):
                indent += "    "
        self.insert_text("\n" + indent)

    def pasting(self):
        """Whether more keys wait already, as when a terminal pastes text."""
        return False

    def indent(self, back=False):
        """Moves the selected lines 4 columns to the right, or back."""
        first = last = self.y
        if sel := self.selection():
            first, last = sel[0][0], sel[1][0]
            if last > first and sel[1][1] == 0:
                last -= 1                       # nothing of that line is selected
        for y in range(first, last + 1):
            line = self.lines[y]
            if back:
                spaces = 1 if line[:1] == "\t" else min(4, len(line) - len(line.lstrip(" ")))
                if spaces:
                    self.delete_at((y, 0), (y, spaces))
                    self.record(False, (y, 0), (y, spaces), line[:spaces])
            elif line:
                self.insert_at((y, 0), "    ")
                self.record(True, (y, 0), (y, 4), "    ")
        if sel:
            self.anchor = (first, 0)
            self.go((last + 1, 0) if last + 1 < len(self.lines) else (last, len(self.lines[last])))
        else:
            self.go((first, max(0, self.x + len(self.lines[first]) - len(line))))

    def undo(self, source, target, name):
        """Undoes the last group of changes in source, and keeps it in target."""
        self.anchor = None
        if not source:
            self.message = "Nothing to " + name
            return
        group = source[-1][0]
        while source and source[-1][0] == group:
            change = source.pop()
            _, inserted, start, end, text = change
            if inserted == (source is self.undos):
                self.delete_at(start, end)
                self.go(start)
            else:
                self.insert_at(start, text)
                self.go(end)
            target.append(change)
        self.changed = True

    # ---- clipboard ----
    def copy(self):
        sel = self.selection()
        if not sel:
            self.message = "Nothing is selected (hold Shift and move the cursor)"
            return False
        text = self.text_between(*sel)
        try:
            with open(CLIPBOARD, "w") as f:
                f.write(text)
        except OSError as e:
            self.message = f"Cannot copy: {e}"
            return False
        self.message = f"Copied {len(text)} characters"
        return True

    def cut(self):
        if self.copy():
            self.delete_selection()

    def cut_line(self):
        self.anchor = (self.y, 0)
        if self.y + 1 < len(self.lines):
            self.go((self.y + 1, 0))
        else:
            self.go((self.y, len(self.lines[self.y])))
        if self.selection():
            self.cut()
        self.anchor = None

    def paste(self):
        try:
            with open(CLIPBOARD) as f:
                text = f.read()
        except FileNotFoundError:
            self.message = "The clipboard is empty"
        except UnicodeError:
            self.message = "What was copied is a picture, not text"
        else:
            self.insert_text(text)

    # ---- finding ----
    def find(self, what):
        """Selects the next place with this text."""
        self.last_search = what
        # From the cursor, around the end, back to the cursor's own line.
        for i in range(len(self.lines) + 1):
            y = (self.y + i) % len(self.lines)
            x = self.lines[y].find(what, self.x if i == 0 else 0)
            if x >= 0:
                self.anchor = (y, x)
                self.go((y, x + len(what)))
                return
        self.message = "Not found: " + what

    # ---- moving ----
    def word_start(self, x):
        line = self.lines[self.y]
        return re.match(r"\w", line[x]) and not (x and re.match(r"\w", line[x - 1]))

    def move(self, k, shift=False, ctrl=False):
        if shift and self.anchor is None:
            self.anchor = (self.y, self.x)
        if not shift:
            sel = self.selection()
            self.anchor = None
            if sel and k in (LEFT, RIGHT) and not ctrl:
                self.go(sel[0] if k == LEFT else sel[1])    # to that end of the selection
                return
        if k in (UP, DOWN, PAGE_UP, PAGE_DOWN):
            by = {UP: -1, DOWN: 1, PAGE_UP: -self.rows, PAGE_DOWN: self.rows}[k]
            self.y = max(0, min(len(self.lines) - 1, self.y + by))
            self.x = min(self.want, len(self.lines[self.y]))
            return
        y, x = self.y, self.x
        if k == HOME:
            y, x = (0 if ctrl else y), 0
        elif k == END:
            y = len(self.lines) - 1 if ctrl else y
            x = len(self.lines[y])
        elif k == LEFT:
            if x:
                x -= 1
                while ctrl and x and not self.word_start(x):
                    x -= 1
            elif y:
                y -= 1
                x = len(self.lines[y])
        elif k == RIGHT:
            size = len(self.lines[y])
            if x < size:
                x += 1
                while ctrl and x < size and not self.word_start(x):
                    x += 1
            elif y + 1 < len(self.lines):
                y, x = y + 1, 0
        self.go((y, x))

    def erase(self, direction):
        """Deletes the selection, or the character on that side."""
        if self.selection():
            self.delete_selection()
            return
        self.anchor = None
        here = (self.y, self.x)
        self.move(direction)
        there = (self.y, self.x)
        if there != here:
            self.delete_range(min(here, there), max(here, there))

    def select_all(self):
        self.anchor = (0, 0)
        self.go((len(self.lines) - 1, len(self.lines[-1])))

    def handle(self, k):
        self.message = ""
        self.group += 1
        special = k >= planpi.SPECIAL
        if k == SHIFT | 9 or k == 9 and self.selection() and "\n" in self.text_between(*self.selection()):
            self.typing = False
            self.indent(k != 9)
            return
        if special or k < 32:
            self.typing = False
        if special:
            base = k & ~(SHIFT | CTRL)
            if base == DELETE:
                self.erase(RIGHT)
            elif base in (UP, DOWN, LEFT, RIGHT, HOME, END, PAGE_UP, PAGE_DOWN):
                self.move(base, bool(k & SHIFT), bool(k & CTRL))
        elif k >= 32:
            self.type_char(chr(k))
        elif k == 10:
            self.new_line()
        elif k == 9:
            self.insert_text(" " * (4 - self.x % 4))
        elif k == 8:
            self.erase(LEFT)
        elif k in self.commands:
            self.commands[k](self)

    commands = {
        ctrl("A"): select_all, ctrl("C"): copy, ctrl("X"): cut, ctrl("V"): paste, ctrl("K"): cut_line,
        ctrl("Z"): lambda self: self.undo(self.undos, self.redos, "undo"),
        ctrl("Y"): lambda self: self.undo(self.redos, self.undos, "redo"),
    }
