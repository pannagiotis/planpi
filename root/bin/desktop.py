"""desktop: shows the folders in /windows as windows. F12 returns to the text screen.

"desktop rio" shows it as rio, which looks and works as in Plan 9, and "desktop desktop" with a bar and titles; without
a word it is as it was last, which is "environment" in /home/settings/general. "start" there says what comes at the start."""
import os
import sys
import time

import notice
import planpi
import _font
import _screen as screen
import fonts
import plumbing
import settings
from window import ROOT, parse, change, read

RIO = False                 # which environment this is; enter() changes these four
BAR = 26                    # height of the bar at the top
TITLE = 24                  # height of a window's title
EDGE = 1                    # width of the line around a window
GRIP = 24                   # how much of a window always stays on the screen at the bottom
CORNER = 20                 # rio: how far from a corner an edge changes both the width and the height
ROW = 18                    # height of a line in a list
PAGE = 4                    # space around the text of a page
HEAD = 20                   # height of a list's header
COLORS = {"black": 0x000000, "white": 0xFFFFFF, "grey": 0x808890, "silver": 0xC8CCD2, "red": 0xC83C3C,
          "green": 0x2E9E50, "blue": 0x2F6FD0, "yellow": 0xE8C840, "orange": 0xE08030, "purple": 0x8A50C0,
          "cyan": 0x30A8B8, "brown": 0x8A6038, "pink": 0xE080B0}
ACCENT = 0x2F6FD0           # these two change with /home/settings/general
WALLPAPER = 0x2C4A6E, 0x16202E
FOCUSABLE = "field", "list", "terminal", "page", "drawing"
WIDTH = HEIGHT = 0           # of the screen
DESKTOPS = 10                # virtual ones: a window is on one of them
HERE = 1                     # the one that is shown
HERE_FILE = ROOT + "/.desktop"      # its number: writing another one there goes to it
CONSOLE_W, CONSOLE_H = planpi.WIDTH * 8, planpi.HEIGHT * 16      # of the terminal, at first
CELL_W, CELL_H = 8, 16


def number(text, default, limit=10000):
    try:
        return max(-limit, min(limit, int(text)))
    except (TypeError, ValueError):
        return default


def color(text, default):
    if not text:
        return default
    if text[0] == "#" and len(text) == 7:
        try:
            return int(text[1:], 16)
        except ValueError:
            return default
    return COLORS.get(text, default)


def darker(c):
    return (c >> 16) * 3 // 4 << 16 | (c >> 8 & 255) * 3 // 4 << 8 | (c & 255) * 3 // 4


def printable(k):
    return 32 <= k < planpi.SPECIAL and not 127 <= k < 160


def fit(text, columns):
    """Shortens a text that is too wide."""
    return text if len(text) <= columns else text[:max(columns - 1, 0)] + "…"


def icon(kind, x, y):
    """16 x 16 pixels."""
    if kind == "folder" or kind == "up":
        screen.fill(x + 1, y + 2, 6, 3, 0xC8962C)
        screen.fill(x + 1, y + 4, 14, 10, 0xE8B848)
        screen.fill(x + 1, y + 13, 14, 1, 0xB07C1C)
        if kind == "up":
            for i in range(4):
                screen.fill(x + 8 - i, y + 5 + i, 2 * i + 1, 1, 0x5C4010)
            screen.fill(x + 7, y + 9, 3, 3, 0x5C4010)
        return
    screen.fill(x + 2, y + 1, 12, 14, 0x808890)
    screen.fill(x + 3, y + 2, 10, 12, 0xFFFFFF)
    if kind == "program":
        screen.fill(x + 3, y + 2, 10, 12, 0x20303C)
        for i in range(3):
            screen.fill(x + 5 + i, y + 5 + i, 2, 1, 0x60E080)
            screen.fill(x + 5 + i, y + 9 - i, 2, 1, 0x60E080)
    elif kind == "picture":
        screen.fill(x + 3, y + 2, 10, 7, 0x80C0F0)
        screen.fill(x + 3, y + 9, 10, 5, 0x40A050)
        screen.fill(x + 9, y + 4, 2, 2, 0xF0D040)
    else:
        for i in range(4):
            screen.fill(x + 5, y + 4 + i * 2, 6 - i % 2 * 2, 1, 0xA0A8B0)


def wrap(text, columns):
    """Breaks lines that are too long, between words where possible."""
    out = []
    columns = max(columns, 1)
    for line in text.split("\n"):
        while len(line) > columns:
            cut = line.rfind(" ", 0, columns + 1)
            if cut <= 0:
                out.append(line[:columns])
                line = line[columns:]
            else:
                out.append(line[:cut])
                line = line[cut + 1:]
        out.append(line)
    return out


def overlap(a, b):
    """The common part of two areas (x0, y0, x1, y1), or None."""
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return (x0, y0, x1, y1) if x0 < x1 and y0 < y1 else None


class Node:
    """A folder: a window, or a part of one."""

    def __init__(self, path, name, parent):
        self.path, self.name, self.parent = path, name, parent
        self.window = parent.window if parent else self
        self.seen = self.seen_contents = self.seen_picture = -1
        self.properties, self.text, self.kind = {}, "", ""
        self.children = []
        self.changed = True
        self.area = (0, 0, 0, 0)            # inside the window
        self.lines = []
        self.split = None                   # the text that lines were made from
        self.cursor = None                  # in a field: an index into text
        self.scroll = self.scroll_x = 0
        self.at = self.anchor = 0           # in a list: the last item chosen, and the start of a range
        self.known_runs = {}                # in a page: see runs
        self.top = None                     # the property that scroll was last set from
        self.whole = False                  # in a field: all of the text is selected
        self.select = None                  # the property that it was last set from
        self.partial = None                 # in a drawing: the areas that have changed, if not everything
        self.there = set()                  # the files in its folder
        self.marked = None                  # in a drawing with copy: yes: (start, end, the text)
        self.origin = 0                     # where marking it began
        self.band = 0, 0                    # in a terminal: what is marked, see _screen.console
        self.view = None                    # in a terminal: the first row, if it isn't the usual one
        self.pressed = False

    def load(self):
        """Reads what has changed on disk. Returns whether anything did."""
        seen = planpi.changes(self.path)
        if seen == self.seen:
            return False
        self.seen = seen
        any_change = self.load_contents()
        try:
            entries = os.ilistdir(self.path)
            names, files = [], set()
            for e in entries:
                if e[1] & 0x4000:
                    if e[0][0] != ".":
                        names.append(e[0])
                else:
                    files.add(e[0])
        except OSError:
            names, files = [], set()
        if self.kind == "drawing" and files != self.there and not (self.changed and self.partial is None):    # a picture that is there now
            new = files ^ self.there
            areas = [(x, y - self.offset(), x + w, y + h - self.offset()) for name, x, y, w, h in self.drawing().pictures() if name in new]
            if areas:
                self.partial = (self.partial or []) + areas
                self.changed = any_change = True
        self.there = files
        old = {c.name: c for c in self.children}
        if len(old) != len(names) or any(n not in old for n in names):
            self.children = [old.get(n) or Node(f"{self.path}/{n}", n, self) for n in names]
            self.changed = any_change = True
        for c in self.children:
            any_change |= c.load()
        return any_change

    def load_contents(self):
        any_change = False
        seen = planpi.changes(self.path + "/contents")
        if seen != self.seen_contents:
            self.seen_contents = seen
            contents = ""
            if seen:
                try:
                    with open(self.path + "/contents") as f:
                        contents = f.read()
                except (OSError, UnicodeError):
                    pass
            if contents or not self.kind or not seen and self.parent:   # empty: about to be written. A window that is gone keeps them, for take_place
                before = self.properties, self.known_runs.get("items")
                self.properties, self.text = parse(contents)
                self.known_runs = {}
                kind = self.properties.get("kind")
                self.kind = "window" if not self.parent else kind or ("text" if self.text else "box")
                if self.cursor is not None:
                    self.cursor = min(self.cursor, len(self.text))
                if kind == "field" and self.get("select") != self.select:
                    self.select = self.get("select")
                    self.whole, self.cursor = True, len(self.text)
                if kind == "drawing":
                    self.partial = self.compare(*before)
                self.changed = any_change = True
        if self.kind == "picture":
            seen = planpi.changes(self.picture())
            if seen != self.seen_picture:
                self.seen_picture = seen
                self.changed = any_change = True
        return any_change

    def picture(self):
        return self.file(self.properties.get("file", "picture.ppm"))

    def file(self, name):
        """The path of a picture. A window of another machine can only show its own, not the files here."""
        return os.path.join(self.path, name.rpartition("/")[2] if self.window.machine() else name)

    def get(self, name, default=None):
        return self.properties.get(name, default)

    def color(self, name, default):
        return color(self.properties.get(name), default)

    def write(self, text=None, **properties):
        """Changes the file, and what is known of it."""
        if self.seen_contents and not planpi.changes(self.path + "/contents"):
            return                              # it is being deleted: don't create it again
        try:
            change(self.path, text, **properties)
        except OSError:
            return                              # deleted, or no room
        self.load_contents()

    def all(self):
        yield self
        for c in self.children:
            yield from c.all()

    def child_at(self, x, y):
        for c in reversed(self.children):
            if c.area[0] <= x < c.area[2] and c.area[1] <= y < c.area[3]:
                return c.child_at(x, y) or c
        return None

    # ---- where everything goes ----
    def natural_size(self, room):
        if self.kind in ("text", "button"):
            label = self.text or self.get("text", "")
            lines = wrap(label, number(self.get("width"), 0) // 8 if number(self.get("width"), 0) > 0 else room // 8)
            w, h = max(len(line) for line in lines) * 8, len(lines) * 16
            return (w + 24, 26) if self.kind == "button" else (w, h)
        if self.kind == "field":
            return room, 26
        if self.kind == "picture":
            return screen.picture(self.picture()) or (64, 64)
        if self.kind == "terminal":
            return CONSOLE_W, CONSOLE_H
        return room, 100

    # ---- the terminal ----
    def terminal_top(self):
        """The number of the first row that is shown."""
        _, _, first, past, _ = screen.console_place()
        if self.view is not None and self.view >= first:
            self.view = None
        return first if self.view is None else max(self.view, first - past)

    def terminal_scroll(self, by):
        first = screen.console_place()[2]
        self.view = max(self.terminal_top() + by, 0)
        if self.view >= first:
            self.view = None

    def terminal_at(self, x, y):
        """The place in the text that is nearest to a point in the part."""
        columns, rows = screen.console_place()[:2]
        return (self.terminal_top() + max(0, min(y // CELL_H, rows - 1))) * columns + max(0, min((x + 4) // CELL_W, columns))

    def terminal_word(self, x, y):
        """The places around the word at a point; what paths and addresses have in them belongs to it."""
        columns = screen.console_place()[0]
        start = self.terminal_at(0, y)
        line = screen.console_text(start, start + columns)
        a = b = min(max(x // CELL_W, 0), columns - 1)
        if a >= len(line) or line[a] in " \"'()[]{}<>|,;":
            return start + a, start + a + 1
        while a and line[a - 1] not in " \"'()[]{}<>|,;":
            a -= 1
        while b < len(line) and line[b] not in " \"'()[]{}<>|,;":
            b += 1
        return start + a, start + b

    # ---- the text at a place, for the plumber ----
    def text_at(self, x, y):
        """(line, number of the character in it), or None."""
        if self.kind == "terminal":
            columns = screen.console_place()[0]
            at = self.terminal_at(x - 4, y)
            row = first = at // columns
            while first > row - 20 and "\n" not in screen.console_text((first - 1) * columns, first * columns + 1):
                if not screen.console_text((first - 1) * columns, first * columns):
                    break
                first -= 1                      # the line began further up
            line = screen.console_text(first * columns, (row + 20) * columns).split("\n")[0]
            at -= first * columns
        elif self.kind == "page":
            row, at = (y - PAGE) // 16 + (self.scroll if self.scrolls() else 0), (x - PAGE) // 8
            line = self.lines[row] if 0 <= row < len(self.lines) else ""
        elif self.kind == "field" and self.get("secret") != "yes":
            row, at = (y - 4) // 16 + self.scroll, (x - 6) // 8 + self.scroll_x
            line = self.lines[row] if 0 <= row < len(self.lines) else ""
        elif self.kind == "drawing":
            return self.drawing().text_at(x, y + self.offset())
        else:
            return None
        return (line, at) if 0 <= at < len(line) else None

    # ---- pages: text in several colors, which a program keeps up to date ----
    def runs(self, name):
        """The runs in a property, "row from to color, ...", as {row: [(from, to, color)]}."""
        out = self.known_runs.get(name)
        if out is not None:
            return out
        out = self.known_runs[name] = {}
        for run in self.get(name, "").split(","):
            words = run.split()
            if len(words) == 4:
                row, start, end = (number(n, -1) for n in words[:3])
                if 0 <= start < end:
                    out.setdefault(row, []).append((start, end, words[3] if name == "styles" else color(words[3], 0x808890)))
        return out

    def scrolls(self):
        """Whether this is a page or drawing that holds all there is, and the desktop scrolls it."""
        return self.kind in ("page", "drawing") and self.get("scrolls") == "yes"

    def step(self):
        """What it scrolls by: rows or pixels."""
        return 16 if self.kind == "page" else 1

    def offset(self):
        return self.scroll if self.kind == "drawing" and self.scrolls() else 0

    def long(self):
        return len(self.lines) if self.kind == "page" else number(self.get("long"), 0, 1 << 26)

    def scroll_to(self, row):
        """Returns whether that made a difference."""
        high = self.area[3] - self.area[1]
        row = max(0, min(row, self.long() - ((high - PAGE) // 16 if self.kind == "page" else high)))
        changed = row != self.scroll
        self.scroll = row
        return changed

    def draw_styled(self, x, y, line, inks, shades, styles, ink):
        """A line with parts that are bold, underlined or large: twice as wide, and over the next line too."""
        ends = sorted({0, len(line)} | {min(n, len(line)) for run in inks + shades + styles for n in run[:2]})
        for start, end in zip(ends, ends[1:]):
            style = next((s for a, b, s in styles if a <= start < b), "")
            large = "large" in style
            width = (end - start) * (16 if large else 8)
            for a, b, c in shades:
                if a <= start < b:
                    screen.fill(x, y, width, 32 if large else 16, c)
            shade = next((c for a, b, c in inks if a <= start < b), ink)
            screen.text(x, y, line[start:end], shade, ("bold" in style) + 2 * large)
            if "underline" in style:
                screen.fill(x, y + (29 if large else 14), width, 1 + large, shade)
            x += width

    def areas(self):
        """The property areas, "x y width height color sides ink, ...", in rows and columns: colors and lines behind the text."""
        out = self.known_runs.get("areas")
        if out is None:
            out = self.known_runs["areas"] = []
            for area in self.get("areas", "").split(","):
                words = area.split()
                if len(words) == 7:
                    x, y, w, h = (number(n, -1, 1 << 24) for n in words[:4])
                    if min(x, y, w, h) >= 0:
                        out.append((x, y, w, h, color(words[4], -1), words[5], color(words[6], 0xA0A8B4)))
        return out

    def draw_page(self, x0, y0, w, h, ink, focused):
        screen.fill(x0, y0, w, h, self.color("background", 0xFFFFFF))
        inks, shades, styles = self.runs("inks"), self.runs("shades"), self.runs("styles")
        first = self.scroll if self.scrolls() else 0
        rows = h // 16 + 2
        for x, row, wide, high, face, sides, edge in self.areas():
            top, last = max(row, first - 1), row + high
            bottom = min(last, first + rows)
            if top >= bottom:
                continue
            x, wide = x0 + PAGE + min(x, 2000) * 8, min(wide, 2000) * 8
            y, high = y0 + PAGE + (top - first) * 16, (bottom - top) * 16
            if face >= 0:
                screen.fill(x, y, wide, high, face)
            if "t" in sides and top == row:
                screen.fill(x, y, wide, 1, edge)
            if "b" in sides and bottom == last:
                screen.fill(x, y + high - 1, wide, 1, edge)
            if "l" in sides:
                screen.fill(x, y, 1, high, edge)
            if "r" in sides:
                screen.fill(x + wide - 1, y, 1, high, edge)
        if first and any("large" in run[2] for run in styles.get(first - 1, ())):       # its lower half
            first -= 1
            y0 -= 16
        for row, line in enumerate(self.lines[first:first + rows], first):
            y = y0 + PAGE + (row - first) * 16
            if row in styles:
                self.draw_styled(x0 + PAGE, y, line, inks.get(row, []), shades.get(row, []), styles[row], ink)
                continue
            for start, end, shade in shades.get(row, ()):
                screen.fill(x0 + PAGE + start * 8, y, (end - start) * 8, 16, shade)
            at = 0
            for start, end, shade in sorted(inks.get(row, ())):
                start = max(start, at)
                if start < end:
                    screen.text(x0 + PAGE + at * 8, y, line[at:start], ink)
                    screen.text(x0 + PAGE + start * 8, y, line[start:end], shade)
                    at = end
            screen.text(x0 + PAGE + at * 8, y, line[at:], ink)
        y0 = self.area[1] + self.window.y + self.window.top
        if self.scrolls():
            self.draw_bar(x0, y0, w, h, self.scroll, (h - PAGE) // 16, len(self.lines))
            return
        place = [number(n, -1) for n in self.get("cursor", "").split()]
        if focused and len(place) == 2 and min(place) >= 0:
            screen.fill(x0 + PAGE - 1 + place[1] * 8, y0 + PAGE + place[0] * 16, 2, 16, ACCENT)
        bar = [number(n, 0, 1 << 29) for n in self.get("scroll", "").split()]
        if len(bar) == 3:
            self.draw_bar(x0, y0, w, h, *bar)

    # ---- drawings: text in any font and size, and areas, wherever a program wants them ----
    def items(self):
        """The lines "fill x y width height color", "picture x y width height file" and "text x y size font color the text"."""
        out = self.known_runs.get("items")
        if out is None:
            out = self.known_runs["items"] = []
            for line in self.text.split("\n"):
                words = line.split(" ", 6 if line.startswith("text ") else 5)
                if len(words) == 7:
                    x, y, size = (number(n, 0, 1 << 20) for n in words[1:4])
                    out.append(("text", x, y, max(10, min(size, 5000)), words[4], color(words[5], 0), words[6]))
                elif len(words) == 6 and words[0] == "picture":
                    out.append(("picture",) + tuple(number(n, 0, 1 << 20) for n in words[1:5]) + (words[5],))
                elif len(words) == 6 and words[0] == "fill":
                    out.append(("fill",) + tuple(number(n, 0, 1 << 20) for n in words[1:5]) + (words[5],))
        return out

    def compare(self, properties, items):
        """The areas of a drawing that look different now; None: all of it."""
        if self.scrolls():
            return None
        now = dict(self.properties)
        properties = dict(properties)
        new = set(self.items())
        cursors = [[number(n, 0, 1 << 20) for n in (p.pop("cursor", None) or "0 0 0").split()] for p in (now, properties)]
        bars = now.pop("scroll", None) != properties.pop("scroll", None)
        if items is None or now != properties or any(len(c) != 3 for c in cursors):
            return None
        old = set(items)
        out = [(x - 1, y, x + 2, y + h) for x, y, h in cursors if cursors[0] != cursors[1]]
        if bars:
            out.append((-6, 0, 0, 1 << 20))
        for item in old ^ new:
            if item[0] != "text":
                out.append((item[1], item[2], item[1] + item[3], item[2] + item[4]))
            else:
                size = item[3] // 10 + 1
                out.append((item[1] - size // 2, item[2] - size - size // 4, 1 << 20, item[2] + size // 2))
        return out

    def picture_at(self, x, y):
        """Whether a drawing has a picture at this place."""
        for line in self.text.split("\n"):
            if line[:8] == "picture ":
                try:
                    left, top, width, height = map(int, line.split(" ", 5)[1:5])
                except ValueError:
                    continue
                if left <= x < left + width and top <= y < top + height:
                    return True
        return False

    def drawing(self):
        out = self.known_runs.get("drawing")
        if out is None:
            out = self.known_runs["drawing"] = _font.Drawing(self.text, lambda name: color(name, 0), fonts.get)
            if self.marked and out.copy(*self.marked[:2]) == self.marked[2]:        # the same text is still there
                out.mark(*self.marked[:2])
            else:
                self.marked = None
        return out

    def mark(self, a, b):
        """Marks the text between two places. Returns the part of the area that looks different."""
        d = self.drawing()
        a, b = min(a, b), max(a, b)
        old = self.marked[:2] if self.marked else (a, a)
        bands = [d.band(*sorted(ends)) for ends in (zip(old, (a, b)) if self.marked and a < b else (old, (a, b)))]
        bands = [band for band in bands if band[0] < band[1]]
        d.mark(a, b)
        self.marked = (a, b, d.copy(a, b)) if a < b else None
        if not bands:
            return None
        x0, y0, x1, y1 = self.area
        shift = y0 - self.offset()
        return overlap(self.area, (x0, shift + min(t for t, _ in bands) - 1, x1, shift + max(b for _, b in bands) + 1))

    def copies(self):
        return self.kind == "drawing" and self.get("copy") == "yes"

    def draw_drawing(self, x0, y0, w, h, clip, focused):
        screen.fill(x0, y0, w, h, self.color("background", 0xFFFFFF))
        top, bottom = clip[1] - y0, clip[3] - y0
        shift = self.offset()
        self.drawing().draw(x0, y0 - shift, top + shift, bottom + shift, lambda name, x, y: screen.picture(self.file(name), x, y))
        place = [number(n, -1, 1 << 20) for n in self.get("cursor", "").split()]
        if focused and len(place) == 3:
            screen.fill(x0 + place[0], y0 + place[1] - shift, 2, place[2], 0x202428)
        bar = [shift, h, self.long()] if self.scrolls() else [number(n, 0, 1 << 29) for n in self.get("scroll", "").split()]
        if len(bar) == 3:
            self.draw_bar(x0, y0, w, h, *bar, 0x606874)

    def draw_bar(self, x0, y0, w, h, first, rows, total, ink=0xA0A8B4):
        if 0 < rows < total:
            size = max(16, h * rows // total)
            screen.fill(x0 + w - 6, y0 + (h - size) * max(0, min(first, total - rows)) // (total - rows), 5, size, ink)

    def layout(self, x0, y0, width, height):
        """Places the parts of a part whose inside is at x0, y0 in the window."""
        below = 8
        if self.scrolls():
            if self.get("top") != self.top:         # "row", or "row number" to go to the same row again
                self.top = self.get("top")
                self.scroll = number((self.top or "0").split(" ")[0], 0, 1 << 29)
            self.scroll_to(self.scroll)
            y0 -= self.scroll * self.step()
        if self.kind == "window" and self.text:
            self.lines = wrap(self.text, (width - 16) // 8)
            below += len(self.lines) * 16 + 8
        for c in self.children:
            x, y = number(c.get("x"), 8), number(c.get("y"), below, 1 << 26)
            if x < 0:
                x += width
            if y < 0:
                y += height
            w, h = number(c.get("width"), None), number(c.get("height"), None)
            if w is None or h is None:
                natural = c.natural_size(max(width - x - 8, 8))
                w = natural[0] if w is None else w
                h = natural[1] if h is None else h
            if w <= 0:
                w = max(width - x + w, 0)
            if h <= 0:
                h = max(height - y + h, 0)
            c.area = (x0 + x, y0 + y, x0 + x + w, y0 + y + h)
            if c.kind == "text":
                c.split = None
                c.lines = wrap(c.text or c.get("text", ""), w // 8)
            else:
                if c.split is not c.text:           # else it is the same text as before
                    c.split, c.lines = c.text, c.text.split("\n")
                    if c.kind == "list" and c.lines[-1] == "":
                        c.lines.pop()
            below = max(below, y + h + 8)
            c.layout(x0 + x, y0 + y, w, h)

    # ---- drawing ----
    def draw(self, left, top, clip, focus):
        """Draws a part of a window whose inside is at left, top on the screen."""
        x0, y0, x1, y1 = self.area
        x0, y0, x1, y1 = x0 + left, y0 + top, x1 + left, y1 + top
        clip = overlap(clip, (x0, y0, x1, y1))
        if not clip:
            return
        w, h = x1 - x0, y1 - y0
        set_clip(clip)
        ink = self.color("color", 0x202428)
        focused = focus is self
        kind = self.kind
        if kind == "page":
            self.draw_page(x0, y0, w, h, ink, focused)
        elif kind == "drawing":
            self.draw_drawing(x0, y0, w, h, clip, focused)
        elif kind == "text":
            if "background" in self.properties:
                screen.fill(x0, y0, w, h, self.color("background", 0xFFFFFF))
            align = self.get("align")
            for i, line in enumerate(self.lines):
                spare = w - len(line) * 8
                x = x0 + (spare if align == "right" else spare // 2 if align == "center" else 0)
                screen.text(x, y0 + i * 16, line, ink)
        elif kind == "button":
            face = self.color("background", 0xE4E7EB)
            screen.fill(x0, y0, w, h, 0x8890A0)
            screen.fill(x0 + 1, y0 + 1, w - 2, h - 2, face)
            if self.pressed:
                screen.shade(x0 + 1, y0 + 1, w - 2, h - 2)
            label = (self.text or self.get("text", self.name)).split("\n")[0]
            room = w - (14 if "drop" in self.properties else 0)
            screen.text(x0 + max((room - len(label) * 8) // 2, 4), y0 + (h - 16) // 2, label, 0xFFFFFF if self.pressed else ink)
            if "drop" in self.properties:
                for i in range(4):
                    screen.fill(x0 + w - 13 + i, y0 + h // 2 - 2 + i, 7 - 2 * i, 1, 0xFFFFFF if self.pressed else ink)
        elif kind in ("field", "list"):
            screen.fill(x0, y0, w, h, ACCENT if focused else 0x9098A4)
            screen.fill(x0 + 1, y0 + 1, w - 2, h - 2, self.color("background", 0xFFFFFF))
            inside = overlap(clip, (x0 + 2, y0 + 2, x1 - 2, y1 - 2))
            if inside:
                set_clip(inside)
                if kind == "field":
                    self.draw_field(x0, y0, w, h, ink, focused)
                else:
                    self.draw_list(x0, y0, w, h, ink, focused)
        elif kind == "picture":
            if not screen.picture(self.picture(), x0, y0):
                screen.fill(x0, y0, w, h, 0xC0C4CA)
                screen.text(x0 + 4, y0 + 4, "no picture", 0x606870)
        elif kind == "terminal":
            screen.fill(x0, y0, w, h, 0x101418)
            top = self.terminal_top()
            screen.console(x0, y0, top, *self.band)
            if self.view is not None:
                _, rows, first, past, _ = screen.console_place()
                self.draw_bar(x0, y0, w, h, top - first + past, rows, past + rows)
        else:
            if "background" in self.properties:
                screen.fill(x0, y0, w, h, self.color("background", 0xFFFFFF))
            if "border" in self.properties:
                frame(x0, y0, w, h, self.color("border", 0x9098A4))
        for c in self.children:
            c.draw(left, top, clip, focus)

    def multiline(self):
        return self.area[3] - self.area[1] >= 42

    def cursor_place(self):
        before = self.text[:self.cursor or 0]
        return before.count("\n"), len(before) - (before.rfind("\n") + 1)

    def show_cursor(self):
        """Scrolls a field so that the cursor can be seen."""
        row, column = self.cursor_place()
        rows, columns = (self.area[3] - self.area[1] - 8) // 16, (self.area[2] - self.area[0] - 12) // 8
        self.scroll = max(min(self.scroll, row), row - max(rows, 1) + 1)
        self.scroll_x = max(min(self.scroll_x, column), column - max(columns, 1) + 1)

    def draw_field(self, x0, y0, w, h, ink, focused):
        top = y0 + (5 if h < 42 else 4)
        for i in range(self.scroll, min(len(self.lines), self.scroll + h // 16 + 1)):
            line = self.lines[i][self.scroll_x:]
            if self.get("secret") == "yes":
                line = "*" * len(line)
            if focused and self.whole:
                screen.fill(x0 + 6, top + (i - self.scroll) * 16, len(line) * 8, 16, 0xBBD6FB)
            screen.text(x0 + 6, top + (i - self.scroll) * 16, line, ink)
        if focused:
            row, column = self.cursor_place()
            screen.fill(x0 + 5 + (column - self.scroll_x) * 8, top + (row - self.scroll) * 16, 2, 16, ACCENT)

    # ---- lists ----
    def head(self):
        return HEAD if "header" in self.properties else 0

    def rows(self):
        return max((self.area[3] - self.area[1] - 4 - self.head()) // ROW, 1)

    def selected(self):
        return {number(n, -1) for n in self.get("selected", "").split()}

    def show_row(self, row):
        self.scroll = max(min(self.scroll, row), row - self.rows() + 1)

    def columns(self, w):
        """[(x, width, right-aligned)] of a list; one of the widths may be 0, for the rest."""
        widths = [number(n, 0) for n in self.get("columns", "0").split()] or [0]
        rest = max(w - 14 - sum(abs(n) for n in widths), 8)
        out, x = [], 6
        for n in widths:
            out.append((x, abs(n) or rest, n < 0))
            x += abs(n) or rest
        return out

    def draw_cells(self, columns, texts, x0, y, shift, ink):
        for i, (x, width, right) in enumerate(columns):
            if i < len(texts):
                text = fit(texts[i], (width - 8 - (shift if i == 0 else 0)) // 8)
                x += width - 12 - len(text) * 8 if right else shift if i == 0 else 0
                screen.text(x0 + x, y, text, ink)

    def draw_list(self, x0, y0, w, h, ink, focused):
        selected, rows, columns = self.selected(), self.rows(), self.columns(w)
        icons = self.get("icons") == "yes"
        if self.head():
            screen.fill(x0 + 1, y0 + 1, w - 2, HEAD, 0xE0E4EA)
            self.draw_cells(columns, self.get("header").split("|"), x0, y0 + 3, 0, 0x505860)
        top = y0 + 2 + self.head()
        self.scroll = max(0, min(self.scroll, len(self.lines) - rows))
        for i in range(self.scroll, min(len(self.lines), self.scroll + rows + 1)):
            y = top + (i - self.scroll) * ROW
            if i in selected:
                screen.fill(x0 + 2, y, w - 4, ROW, ACCENT if focused else 0x8FA6C8)
            texts = self.lines[i].split("\t")
            if icons:
                icon(texts.pop(0), x0 + 5, y + 1)
            self.draw_cells(columns, texts, x0, y + 1, 20 if icons else 0, 0xFFFFFF if i in selected else ink)
        if len(self.lines) > rows:
            room = h - 4 - self.head()
            size = max(12, room * rows // len(self.lines))
            screen.fill(x0 + w - 7, top + (room - size) * self.scroll // (len(self.lines) - rows), 4, size, 0xA0A8B4)


def set_clip(area):
    screen.clip(area[0], area[1], area[2] - area[0], area[3] - area[1])


def frame(x, y, w, h, ink):
    screen.fill(x, y, w, 1, ink)
    screen.fill(x, y + h - 1, w, 1, ink)
    screen.fill(x, y, 1, h, ink)
    screen.fill(x + w - 1, y, 1, h, ink)


class Window(Node):
    """x, y: the outer corner. width, height: the inside, below the title."""

    def __init__(self, name, place):
        super().__init__(f"{ROOT}/{name}", name, None)
        self.place = place                      # where it goes if the file doesn't say
        self.x = self.y = 0
        self.width = self.height = 100
        self.focus = self.focus_name = None     # the part, and the property
        self.closing = False
        self.new = True                         # nobody has looked yet where it was started
        self.minimized = self.maximized = False
        self.desktop = HERE                     # until the file says another
        self.front = None                       # the property that it last came to the front for
        self.top = TITLE                        # height of what is above the inside

    @property
    def hidden(self):
        return self.minimized or self.desktop != HERE

    def holds(self, x, y):
        """Whether a place on the screen is in the window, if nothing covers it."""
        return not self.hidden and self.x <= x < self.x + self.width + 2 * EDGE and self.y <= y < self.y + self.top + self.height + EDGE

    def arrange(self):
        self.top = GRIP if RIO and self.foreign() else TITLE
        self.minimized = self.get("minimized") == "yes"
        desktop = number(self.get("desktop"), 0)
        if 1 <= desktop <= DESKTOPS:
            self.desktop = desktop
        self.maximized = self.get("maximized") == "yes" and self.resizable()
        w, h = number(self.get("width"), 0), number(self.get("height"), 0)
        if w <= 0 or h <= 0:                    # as large as what is in it
            longest = max(len(line) for line in self.text.split("\n")) * 8 + 16 if self.text else 0
            self.layout(0, 0, w or max(200, min(longest, 480)), h or 100)
            areas = [c.area for c in self.children]
            if w <= 0:
                w = max([200, min(longest, 480)] + [a[2] + 8 for a in areas])
            if h <= 0:
                h = max([40, len(self.lines) * 16 + 16 if self.text else 0] + [a[3] + 8 for a in areas])
        self.width, self.height = max(60, min(w, 2000)), max(20, min(h, 2000))
        middle = self.get("place") == "center"
        self.x = number(self.get("x"), (WIDTH - self.width) // 2 if middle else self.place[0])
        self.y = number(self.get("y"), max(BAR, (HEIGHT - self.height) * 2 // 5) if middle else self.place[1])
        self.x = max(40 - self.width, min(self.x, WIDTH - 40))
        self.y = max(BAR, min(self.y, HEIGHT - GRIP))
        if self.maximized:                      # the file keeps the size to go back to
            self.x, self.y, (self.width, self.height) = 0, BAR, whole(self.top)
        self.lines = []
        self.layout(0, 0, self.width, self.height)
        parts = list(self.all())
        name = self.get("focus")
        if self.focus not in parts or name != self.focus_name:      # the program has changed it, too
            able = [p for p in parts if p.kind in FOCUSABLE]
            wanted = [p for p in able if inner_name(p) == name]
            old, self.focus = self.focus, (wanted or [p for p in able if p is self.focus] or able or [None])[0]
            self.focus_name = name if wanted else None      # not there yet, as when the window comes from another machine: look again
            if self.focus and self.focus is not old:
                self.focus.changed = True
                self.take_cursor(self.focus)
                if old:
                    old.changed = True

    def take_cursor(self, part):
        if part.kind == "field" and part.cursor is None:
            part.cursor = len(part.text)
            part.show_cursor()

    def title(self):
        if self.machine():                          # first, so that a long title can't hide it
            return f"{self.machine()}: {self.get('title', self.name)}"
        space = self.get("space")                   # what it shows may be from other folders than it seems
        return self.get("title", self.name) + (f" [{space}]" if space else "")

    def machine(self):
        """The machine that its program runs on, if it is another one: /bin/linkd.py says so."""
        return self.get("machine")

    def foreign(self):
        """Whether what it shows may be from somewhere else than it seems. Then its title is always there."""
        return self.machine() or self.get("space")

    def resizable(self):
        return self.get("resizable") != "no"

    def button_at(self, x):
        """The button in the title at x inside the window: close, maximize, minimize or None."""
        n = (self.width - 1 - x) // 20
        names = ("close", "maximize", "minimize") if self.resizable() else ("close", "minimize")
        return names[n] if 0 <= n < len(names) else None

    def pid(self):
        """The program that made the window. If it is limited, only the kernel is believed."""
        return max(planpi.owner(self.path) or 0, 0) or number(self.get("pid"), 0, 1 << 29)

    def outer(self):                            # with the shadow
        shadow = 0 if RIO else 6
        return self.x, self.y, self.x + self.width + 2 * EDGE + shadow, self.y + self.top + self.height + EDGE + shadow

    def side(self, ix, iy):
        """rio: the edges at a place, as (-1, 0 or 1, -1, 0 or 1); None: inside."""
        if 0 <= ix < self.width and 0 <= iy < self.height:
            return None
        w, h = self.width, self.height
        across = -1 if ix < 0 else 1 if ix >= w else 0
        down = -1 if iy < 0 else 1 if iy >= h else 0
        if down and not across:                 # near a corner, both
            across = -1 if ix < CORNER else 1 if ix >= w - CORNER else 0
        elif across and not down:
            down = -1 if iy < CORNER else 1 if iy >= h - CORNER else 0
        return across, down

    def paint(self, damage, active):
        x, y, w, h, top = self.x, self.y, self.width + 2 * EDGE, self.height + self.top + EDGE, self.top
        set_clip(damage)
        if RIO:
            edge = (0xB06020 if active else 0xE0B890) if self.foreign() else 0x55AAAA if active else 0x9EEEEE
            screen.fill(x, y, w, top, edge)
            screen.fill(x, y + h - EDGE, w, EDGE, edge)
            screen.fill(x, y, EDGE, h, edge)
            screen.fill(x + w - EDGE, y, EDGE, h, edge)
            if top > EDGE:
                screen.text(x + 8, y + 4, self.title()[:max((w - 16) // 8, 0)], 0xFFFFFF if active else 0x503010)
        else:
            self.paint_title(x, y, w, h, active)
        inside = overlap(damage, (x + EDGE, y + top, x + EDGE + self.width, y + top + self.height))
        if inside:
            set_clip(inside)
            screen.fill(x + EDGE, y + top, self.width, self.height, self.color("background", 0xF2F4F7))
            for i, line in enumerate(self.lines):
                screen.text(x + EDGE + 8, y + top + 8 + i * 16, line, self.color("color", 0x202428))
            for c in self.children:
                c.draw(x + EDGE, y + top, inside, self.focus if active else None)
            if self.resizable() and not self.maximized and not RIO:
                set_clip(inside)
                for i in range(3):
                    screen.fill(x + w - 4 - i * 3, y + h - 4 - i * 3, 2 + i * 3, 1, 0x9098A4)

    def paint_title(self, x, y, w, h, active):
        screen.shade(x + w, y + 6, 6, h)
        screen.shade(x + 6, y + h, w - 6, 6)
        frame(x, y, w, h, 0x1C3E70 if active else 0x59616C)
        if active:
            screen.gradient(x + 1, y + 1, w - 2, TITLE - 1, ACCENT, darker(ACCENT))
        else:
            screen.fill(x + 1, y + 1, w - 2, TITLE - 1, 0x8A93A0)
        room = (w - (76 if self.resizable() else 56)) // 8
        screen.text(x + 8, y + 5, self.title()[:max(room, 0)], 0xFFFFFF)
        at = x + w - 42
        if self.resizable():
            screen.fill(at, y + 4, 17, 17, darker(ACCENT) if active else 0x9AA2AE)
            if self.maximized:                  # two windows: back to the size before
                frame(at + 6, y + 7, 8, 8, 0xFFFFFF)
                screen.fill(at + 3, y + 10, 8, 8, darker(ACCENT) if active else 0x9AA2AE)
                frame(at + 3, y + 10, 8, 8, 0xFFFFFF)
            else:
                frame(at + 4, y + 8, 9, 9, 0xFFFFFF)
                screen.fill(at + 4, y + 9, 9, 1, 0xFFFFFF)
            at -= 20
        screen.fill(at, y + 4, 17, 17, darker(ACCENT) if active else 0x9AA2AE)
        screen.fill(at + 4, y + 15, 9, 2, 0xFFFFFF)
        screen.fill(x + w - 22, y + 4, 17, 17, 0xC84848 if active else 0x9AA2AE)
        screen.text(x + w - 17, y + 5, "x", 0xFFFFFF)

    def tell(self, event):
        """Adds a line to the events file, for the window's program."""
        path = self.path + "/events"
        if self.seen_contents and not planpi.changes(self.path + "/contents"):
            return                              # it is being deleted
        try:
            if not os.path.exists(path) or os.stat(path)[6] < 65536:
                planpi.append(path, event + "\n")
        except OSError:
            pass                                # the folder has just been deleted


class Menu:
    def __init__(self, items, x, y, least):
        self.items, self.x, self.y, self.least, self.at = items, x, y, least, -1
        self.ready = False                      # opened with an item under the pointer
        self.row = max(16, min(24, (HEIGHT - BAR - 8) // max(len(items), 1)))       # closer together on a small screen

    def area(self):
        w = max(self.least, max(len(label) for label, _ in self.items) * 8 + 24 + 16 * any(isinstance(action, list) for _, action in self.items))
        h = len(self.items) * self.row + 8
        x, y = max(min(self.x, WIDTH - w), 0), max(min(self.y, HEIGHT - h), BAR)
        return x, y, x + w, y + h


class Start:
    """A menu's action that starts a program; the right button offers to do it as the administrator."""

    def __init__(self, path):
        self.path = path

    def __call__(self):
        start(self.path)


class Launcher:
    """Super+D: type a part of a program's name, and Enter starts it."""
    WIDTH, ROWS = 420, 12

    def __init__(self, items):
        """items: [(label, action)]"""
        self.items, self.typed, self.at = items, "", 0
        self.latin = self.other_alphabet()
        self.found = items

    def other_alphabet(self):
        """{letter: the one on the same key of the us layout}: the names of programs are in Latin letters."""
        def plain(name):
            with open("/lib/keyboards/" + name) as f:
                return "\n".join(f.read().split("plain:\n")[1].split("\n")[:4])
        try:
            return dict(zip(plain(planpi.layout()), plain("us")))
        except (OSError, IndexError, UnicodeError):
            return {}

    def area(self):
        x = (WIDTH - self.WIDTH) // 2
        y = max(BAR, HEIGHT // 6)
        return x, y, x + self.WIDTH, y + 48 + self.ROWS * 24

    def look(self):
        wanted = {self.typed.lower().strip(), "".join(self.latin.get(c, c) for c in self.typed.lower()).strip()}
        def order(label):
            """0: begins with it, 1: a word does, 2: it is somewhere, None: nowhere."""
            label = label.lower()
            return min((0 if label.startswith(t) else 1 if " " + t in label else 2 for t in wanted if t in label), default=None)
        ranked = [(order(label), i) for i, (label, _) in enumerate(self.items)]
        self.found = [self.items[i] for rank, i in sorted(r for r in ranked if r[0] is not None)]
        self.at = 0

    def first(self):
        return max(0, self.at - self.ROWS + 1)

    def item_at(self, x, y):
        """The item under the pointer, or None."""
        x0, y0, x1, _ = self.area()
        at = self.first() + (y - y0 - 42) // 24
        return at if x0 <= x < x1 and y >= y0 + 42 and at < min(len(self.found), self.first() + self.ROWS) else None

    def draw(self):
        x0, y0, x1, y1 = self.area()
        screen.fill(x0, y0, x1 - x0, y1 - y0, 0x2A3340)
        frame(x0, y0, x1 - x0, y1 - y0, 0x8A93A0)
        screen.fill(x0 + 8, y0 + 8, x1 - x0 - 16, 28, 0xFFFFFF)
        shown = self.typed[-46:]
        screen.text(x0 + 14, y0 + 14, shown or "Open an application: type its name", 0x202428 if shown else 0x8A93A0)
        screen.fill(x0 + 14 + len(shown) * 8, y0 + 12, 2, 20, 0x202428)
        first = self.first()
        for i, (label, _) in enumerate(self.found[first:first + self.ROWS]):
            y = y0 + 42 + i * 24
            if first + i == self.at:
                screen.fill(x0 + 8, y, x1 - x0 - 16, 24, ACCENT)
            screen.text(x0 + 14, y + 4, fit(label, 48), 0xFFFFFF)
        if not self.found:
            screen.text(x0 + 14, y0 + 46, "No application has this in its name", 0x98A2B0)

    def key(self, k):
        """Returns True to start what is marked, False to close."""
        if k == 27:
            return False
        if k in (10, 13):
            return True if self.found else None
        if k in (planpi.UP, planpi.DOWN, 9, 9 | planpi.SHIFT) and self.found:
            self.at = (self.at + (1 if k in (planpi.DOWN, 9) else -1)) % len(self.found)
        elif k == 8:
            self.typed = self.typed[:-1]
            self.look()
        elif printable(k) and len(self.typed) < 60:
            self.typed += chr(k)
            self.look()


class Question:
    """Something is to be done as the administrator: asks for the password. No window, and no file: other programs can
    neither read what is typed here, nor click here. The kernel says what it is about, and compares the password."""
    WIDTH, LINES = 520, 6

    def __init__(self, number, text, change, first):
        self.number, self.change, self.first, self.note, self.at = number, change, first, "", 0
        self.names = (["Password until now"] if change and not first else []) + (["New password", "The same again"] if change or first else ["Password"])
        self.typed = [""] * len(self.names)
        about = ("Another password for the administrator" if change else "A program, or a line, is to run with all rights, also for files outside of /home:")
        self.lines = wrap(about, 60)
        if first:
            self.lines += wrap("The administrator has no password yet. Choose one, with at least 6 characters.", 60)
        whole = wrap(text.strip(), 60) if text.strip() else []
        self.what = whole if len(whole) <= self.LINES else whole[:self.LINES - 1] + [f"... and {sum(map(len, whole[self.LINES - 1:]))} more characters"]
        self.buttons = "OK" if change else "Allow", "No"

    def height(self):
        return 48 + 18 * (len(self.lines) + len(self.what)) + (16 if self.what else 0) + 34 * len(self.names) + 64

    def area(self):
        x, y = (WIDTH - self.WIDTH) // 2, max((HEIGHT - self.height()) // 3, BAR)
        return x, y, x + self.WIDTH, y + self.height()

    def places(self):
        """[(x0, y0, x1, y1)] of the fields, and of the buttons."""
        x0, y0, x1, y1 = self.area()
        fields = [(x0 + 180, y1 - 64 - 34 * (len(self.names) - i), x1 - 16, y1 - 38 - 34 * (len(self.names) - i)) for i in range(len(self.names))]
        return fields, [(x1 - 208, y1 - 40, x1 - 116, y1 - 12), (x1 - 108, y1 - 40, x1 - 16, y1 - 12)]

    def draw(self):
        x0, y0, x1, y1 = self.area()
        screen.shade(0, 0, WIDTH, HEIGHT)
        screen.fill(x0, y0, x1 - x0, y1 - y0, 0xF4F5F7)
        screen.fill(x0, y0, x1 - x0, 28, 0xA03030)
        frame(x0, y0, x1 - x0, y1 - y0, 0x601818)
        screen.text(x0 + 16, y0 + 6, "Administrator", 0xFFFFFF)
        y = y0 + 40
        for line in self.lines:
            screen.text(x0 + 16, y, line, 0x202428)
            y += 18
        if self.what:
            screen.fill(x0 + 12, y + 2, x1 - x0 - 24, len(self.what) * 18 + 8, 0xFFFFFF)
            y += 6
            for line in self.what:
                screen.text(x0 + 16, y, line, 0xA03030)
                y += 18
        fields, buttons = self.places()
        for i, (fx0, fy0, fx1, fy1) in enumerate(fields):
            screen.text(x0 + 16, fy0 + 5, self.names[i], 0x202428)
            screen.fill(fx0, fy0, fx1 - fx0, fy1 - fy0, 0xFFFFFF)
            frame(fx0, fy0, fx1 - fx0, fy1 - fy0, ACCENT if i == self.at else 0xB0B6BE)
            shown = min(len(self.typed[i]), 36)
            screen.text(fx0 + 6, fy0 + 5, "*" * shown, 0x202428)
            if i == self.at:
                screen.fill(fx0 + 7 + shown * 8, fy0 + 4, 2, 18, 0x202428)
        for i, (bx0, by0, bx1, by1) in enumerate(buttons):
            screen.fill(bx0, by0, bx1 - bx0, by1 - by0, 0x50606E if i else 0xA03030)
            screen.text((bx0 + bx1 - len(self.buttons[i]) * 8) // 2, by0 + 6, self.buttons[i], 0xFFFFFF)
        screen.text(x0 + 16, y1 - 34, self.note, 0xC83C3C)

    def key(self, k):
        """Returns True to answer with what is typed, False for no."""
        if k == 27:
            return False
        if k in (10, 13):
            if self.at == len(self.names) - 1:
                return True
            self.at += 1
        elif k in (9, 9 | planpi.SHIFT, planpi.DOWN, planpi.UP):
            self.at = (self.at + (1 if k in (9, planpi.DOWN) else -1)) % len(self.names)
        elif k == 8:
            self.typed[self.at] = self.typed[self.at][:-1]
        elif printable(k) and len((self.typed[self.at] + chr(k)).encode()) <= 64:
            self.typed[self.at] += chr(k)

    def answer(self):
        """Returns whether that was all."""
        new = None
        if self.change or self.first:
            new, again = self.typed[-2:]
            if new != again or len(new) < 6:
                self.note = "At least 6 characters" if len(new) < 6 else "These two are not the same"
                self.typed[-2:] = "", ""
                self.at = len(self.names) - 2
                return False
        r = screen.answer(self.number, None if self.first else self.typed[0], new)
        if r in (1, -1):
            return True
        self.note = "That is not the password" if r == 0 else "There is no room for it"
        self.typed, self.at = [""] * len(self.names), 0
        return False


DIGITS = "75557", "26227", "71747", "71717", "55711", "74717", "74757", "71111", "75757", "75717"     # five rows of three points each


def large(x, y, text, size, ink):
    """Text of digits, in points of this size: each digit is 3 wide and 5 high, with 1 between them."""
    for c in text:
        for row, points in enumerate(DIGITS[int(c)]):
            for column in range(3):
                if int(points) & 4 >> column:
                    screen.fill(x + column * size, y + row * size, size, size, ink)
        x += 4 * size


class Desktop:
    def __init__(self):
        self.question = None                    # for the administrator's password: it is above everything, and gets all keys
        self.windows = []                       # minimized ones first; the last one is on top
        self.shown_active = None                # the active window when the screen was last drawn
        self.hosts = {}                         # window: the terminal in whose place it is; that one isn't in the list
        self.put_away = {}                      # desktop: names of the windows that "Show desktop" minimized there
        self.looked = False                     # the windows that were there at the start are known
        self.seen_here = -1
        self.placing = None                     # Super+R, Super+M: [Resize or Move, window, (x, y, width, height), where the mouse was, whether it filled the screen]
        self.launcher = None                    # Super+D
        self.boxes = []                         # the small numbers, in the bar or rio's corner: (x0, x1, desktop)
        self.shown_used = {1}                   # rio: the numbers in its corner when it was last drawn
        self.overview = None                    # after a change of the desktop: until when the ten large numbers are shown
        self.switch = None                      # during Alt+Tab: (windows, number of the chosen one)
        self.damaged = []
        self.menus = []                         # the open ones: each belongs to an item of the one before
        self.held = None                        # the button that opened the menu is still down: (x, y, when)
        self.outline = None                     # rio: where the window will be that is moved or pulled: (x0, y0, x1, y1)
        self.last = "New"                       # rio: what was chosen last
        self.copying = None                     # after a choice in a picture's menu: (file, its changes() before, when)
        self.grab = None                        # what the pressed mouse button holds
        self.last_click = (0, None, -1)
        self.mouse, self.hand = (0, 0), False   # where it is, and what it looks like
        self.clock = ""
        self.mode = None                        # rio: (what the next press is for: New, Resize, Move, Delete or Hide; its window or None)
        self.layout = planpi.layout()            # of the keyboard
        self.button = 0                         # the mouse button that holds what is in grab
        self.wanted = {}                        # pid: (x, y, width, height) for the window that it will make
        self.saving = {}                        # the folder of a window: the program that asks where its file goes
        self.ending = None                      # after "Power off": how long the programs have, and terminals to close later
        self.hint, self.hint_until = "", None   # rio: a line at the bottom, and when it goes
        self.console = None                     # the size of the terminal: (columns, rows)
        self.count = 0
        self.tabs = []
        self.seen_settings = -1
        self.picture = self.hanging = None      # wallpaper: a PPM file, or what screen.wallpaper() has
        self.first_desktop()
        self.read_settings()

    def read_settings(self):
        global ACCENT, WALLPAPER
        seen = planpi.changes(settings.FILE)
        if seen == self.seen_settings:
            return
        self.seen_settings = seen
        chosen = settings.load()
        if enter(chosen.get("environment")):
            self.stop()
            self.menus = []
            for w in self.windows:              # their programs go on; those that fill the screen are told their new size
                w.changed = True
                self.rearrange(w)
        self.set_screen(chosen.get("screen", ""))
        ACCENT = color(chosen.get("accent"), 0x2F6FD0)
        paper = chosen.get("wallpaper", "")
        self.picture = paper if paper.startswith("/") and screen.picture(paper) else None
        self.hang(paper if paper.startswith("/") and not self.picture else None)
        colors = paper.split() if not paper.startswith("/") else []
        first = color(colors[0] if colors else "", 0x2C4A6E)
        WALLPAPER = first, color(colors[1], first) if len(colors) > 1 else first if colors else 0x16202E
        self.clock_format = "%I:%M %p" if chosen.get("clock") == "12" else "%H:%M"
        self.clock = ""
        self.damage(0, 0, WIDTH, HEIGHT)

    def hang(self, path):
        """Makes a PNG, JPEG or GIF the wallpaper; None: takes it down."""
        now = path and (path, planpi.changes(path), WIDTH, HEIGHT)
        if now == self.hanging:
            return
        self.hanging = now
        try:
            if path:
                with open(path, "rb") as f:
                    path = f.read()
            screen.wallpaper(path)
        except (OSError, MemoryError):
            screen.wallpaper(None)

    def set_screen(self, wanted):
        """Changes the size of the screen: "1280x800"."""
        global WIDTH, HEIGHT
        w, _, h = wanted.replace(" ", "").partition("x")
        w, h = number(w, 1024), number(h, 768)
        if (w, h) == (WIDTH, HEIGHT):
            return
        try:
            WIDTH, HEIGHT = screen.open(w, h)
        except OSError:                         # this card can't, or there is no memory
            if WIDTH:
                return
            WIDTH, HEIGHT = screen.open()
        self.stop()
        self.menus = []
        self.damaged = []
        for win in self.windows:                # none may be out of reach now
            x, y = min(win.x, max(0, WIDTH - 2 * EDGE - win.width)), min(win.y, max(BAR, HEIGHT - win.top - EDGE - win.height))
            if not win.maximized and (x, y) != (win.x, win.y):
                win.write(x=x, y=y)
            self.rearrange(win)
        self.damage(0, 0, WIDTH, HEIGHT)

    # ---- keeping up with the files ----
    def damage(self, x0, y0, x1, y1):
        new = (max(x0, 0), max(y0, 0), min(x1, WIDTH), min(y1, HEIGHT))
        if new[0] >= new[2] or new[1] >= new[3]:
            return
        again = True
        while again:                            # areas that overlap become one
            again = False
            for old in self.damaged:
                if overlap(old, new):
                    self.damaged.remove(old)
                    new = min(old[0], new[0]), min(old[1], new[1]), max(old[2], new[2]), max(old[3], new[3])
                    again = True
                    break
        self.damaged.append(new)

    def active(self):
        """The window that gets the keys, or None."""
        return self.windows[-1] if self.windows and not self.windows[-1].hidden else None

    def damage_window(self, w):
        if not w.hidden:
            self.damage(*w.outer())

    def damage_part(self, part, area=None):
        w = part.window
        if w.hidden:
            return
        a = area or part.area
        inside = overlap(a, (0, 0, w.width, w.height))
        if inside:
            self.damage(w.x + EDGE + inside[0], w.y + w.top + inside[1], w.x + EDGE + inside[2], w.y + w.top + inside[3])

    def damage_bar(self):
        self.damage(0, 0, WIDTH, BAR)

    def update(self):
        """Compares /windows with what is shown."""
        try:
            names = [e[0] for e in os.ilistdir(ROOT) if e[1] & 0x4000 and e[0][0] != "."]
        except OSError:
            names = []
        for w in self.windows[:]:
            if w.name not in names:
                self.damage_window(w)
                self.damage_bar()
                place = self.windows.index(w)
                self.windows.remove(w)
                if self.grab and self.grab[1] is w:
                    self.grab = None
                host = self.hosts.pop(w, None)
                if host and host.name in names:
                    self.windows.insert(place, host)
                    self.take_place(host, w)
        self.hosts = {guest: host for guest, host in self.hosts.items() if host.name in names}
        known = [w.name for w in self.windows] + [w.name for w in self.hosts.values()]
        for name in names:
            if name not in known:
                step = self.count % 10
                self.count += 1
                w = Window(name, (40 + step * 34, 56 + step * 30))
                if not self.looked:             # no number in its file: the first
                    w.desktop = 1
                self.windows.append(w)
                self.damage_bar()
        for w in self.windows[:]:
            if w.load():
                if w.properties and w.desktop != 1 and not w.get("desktop"):
                    w.write(desktop=w.desktop)
                if w.new and w.properties and w.pid():      # not before its program has said what it wants
                    w.new = False
                    place = self.wanted.pop(w.pid(), None)
                    if place:
                        self.put(w, *place)
                    else:
                        self.open_inside(w)
                if not self.looked:
                    w.front = w.get("front")    # that was before F12
                if w.get("front") != w.front:
                    w.front = w.get("front")
                    if w.front and w in self.windows and not self.grab:
                        self.focus(w)
                self.rearrange(w)
            if "save as" in w.there and "save as" not in (c.name for c in w.children):
                self.save_for(w)
        self.looked = True
        self.order()
        if self.placing and (self.placing[1] not in self.windows or self.placing[1].hidden):
            self.end_place(False)

    def order(self):
        self.windows.sort(key=lambda w: not w.hidden)

    def open_inside(self, w):
        """The window of a program that was started in a term9 takes the place of that one until it is closed."""
        try:
            with open(f"/proc/{w.pid()}/terminal") as f:
                path = f.read().strip()
        except OSError:
            return
        host = next((h for h in self.windows if h.path == path and h is not w), None)
        if not host or w.machine():
            return
        self.damage_window(host)
        self.windows.remove(host)
        if self.grab and self.grab[1] is host:
            self.grab = None
        self.hosts[w] = host
        w.arrange()
        self.take_place(w, host)

    def take_place(self, w, old):
        """Puts a window where another one was, in its size if it can have any."""
        new = {"x": old.get("x", old.x), "y": old.get("y", old.y)}
        if w.resizable() and old.resizable():
            new.update({name: old.get(name) for name in ("width", "height", "maximized", "inside")})
        w.desktop = old.desktop
        w.write(minimized=old.get("minimized"), desktop=old.desktop if old.desktop != 1 else None, **new)
        self.rearrange(w)
        self.damage_window(w)
        self.damage_bar()
        if w.resizable() and old.resizable():
            w.tell(f"resize {w.width} {w.height}")

    def rearrange(self, w):
        """Damages only the parts of a window that look different now."""
        before = (0, 0, 0, 0) if w.hidden else w.outer()
        areas = [(p, p.area) for p in w.all()]
        w.arrange()
        if w.name == "Terminal":
            self.fit_terminal(w)
        most = whole(w.top)
        if w.maximized:                         # its program can read there how large it is
            if w.get("inside") != f"{w.width} {w.height}":
                w.write(inside=f"{w.width} {w.height}")
                w.tell(f"resize {w.width} {w.height}")
        elif w.resizable() and (w.width > most[0] or w.height > most[1]):
            w.write(width=min(w.width, most[0]), height=min(w.height, most[1]), x=max(0, min(w.x, WIDTH - 2 * EDGE - w.width)), y=max(BAR, min(w.y, HEIGHT - w.top - EDGE - w.height)))
            w.arrange()
            w.tell(f"resize {w.width} {w.height}")
        if w.changed or not w.hidden and w.outer() != before:
            self.damage(*before)
            self.damage_window(w)
            self.damage_bar()
        else:
            for part, area in areas:
                if part.changed and part.partial is not None and part.area == area:
                    for x0, y0, x1, y1 in part.partial:
                        x, y = area[2] if x0 < 0 and x1 == 0 else area[0], area[1]
                        inside = overlap(area, (x + x0, y + y0, x + x1, y + y1))
                        if inside:
                            self.damage_part(part, inside)
                elif part.changed or part.area != area:
                    self.damage_part(part, area)
                    self.damage_part(part)
        for p in w.all():
            p.changed, p.partial = False, None

    def remove_dead(self):
        for w in self.windows + list(self.hosts.values()):
            pid = w.pid()
            if pid and not planpi.running(pid):
                delete(w.path)

    # ---- drawing ----
    def redraw(self):
        active = self.active()
        if active is not self.shown_active:     # their titles look different now
            for w in active, self.shown_active:
                if w in self.windows:
                    self.damage_window(w)
            self.shown_active = active
            self.damage_bar()
        if RIO and self.used() != self.shown_used:
            self.shown_used = self.used()
            self.damage(WIDTH - 208, HEIGHT - 28, WIDTH - 8, HEIGHT - 8)
        windows = [w for w in self.windows if not w.hidden]
        for area in self.damaged:
            covered = 0                         # nothing below a window that hides it all
            for i, w in enumerate(windows):
                if (w.x <= area[0] and w.y <= area[1] and w.x + w.width + 2 * EDGE >= area[2]
                        and w.y + w.top + w.height + EDGE >= area[3]):
                    covered = i + 1
            set_clip(area)
            if not covered:
                if RIO:
                    screen.fill(0, 0, WIDTH, HEIGHT, 0x777777)
                    self.boxes = []
                    if self.used() != {1}:      # no bar: the numbers are in the corner, behind the windows
                        self.draw_numbers(WIDTH - 8, HEIGHT - 28)
                elif not screen.wallpaper():
                    screen.gradient(0, 0, WIDTH, HEIGHT, *WALLPAPER)
                if self.picture and not RIO:
                    w, h = screen.picture(self.picture) or (0, 0)
                    screen.picture(self.picture, (WIDTH - w) // 2, (HEIGHT + BAR - h) // 2)
            for w in windows[max(covered - 1, 0):]:
                if overlap(area, w.outer()):
                    w.paint(area, w is active)
            set_clip(area)
            if area[1] < BAR:
                self.draw_bar()
            if self.placing:
                self.draw_placing()
            self.draw_rio()
            self.draw_menu()
            if self.overview is not None:
                self.draw_overview()
            if self.switch:
                self.draw_switch()
            if self.launcher:
                self.launcher.draw()
            if self.question:
                self.question.draw()
            screen.show(area[0], area[1], area[2] - area[0], area[3] - area[1])
        self.damaged = []

    def draw_bar(self):
        screen.gradient(0, 0, WIDTH, BAR, 0x2A3340, 0x1A212B)
        if self.menus and (self.menus[0].x, self.menus[0].y) == (0, BAR):
            screen.fill(0, 0, 72, BAR, ACCENT)
        screen.text(12, 5, "Plan Π", 0xFFFFFF)
        self.tabs = []
        x = 84
        windows = sorted((w for w in self.windows if w.desktop == HERE), key=lambda w: w.name)
        layout_x, clock_x = self.bar_places()
        right = self.draw_numbers(layout_x - 6, 3)
        room = min(150, (right - 88) // max(len(windows), 1))
        for w in windows:
            title = w.title()[:max((room - 20) // 8, 0)]
            width = len(title) * 8 + 16
            screen.fill(x, 3, width, BAR - 6, 0x3E5F92 if w is self.active() else 0x242C37 if w.minimized else 0x38424F)
            screen.text(x + 8, 5, title, 0x98A2B0 if w.minimized else 0xFFFFFF)
            self.tabs.append((x, x + width, w))
            x += width + 4
        screen.text(clock_x, 5, self.clock, 0xFFFFFF)
        layout = planpi.layout().upper()[:3]
        screen.fill(layout_x, 3, len(layout) * 8 + 10, BAR - 6, 0x38424F)
        screen.text(layout_x + 5, 5, layout, 0xFFFFFF)

    def draw_numbers(self, right, y):
        """The desktops that have windows, and this one. Returns where they begin."""
        self.boxes = []
        for n in sorted(self.used(), reverse=True):
            width = 16 + 8 * (n > 9)
            right -= width
            screen.fill(right, y, width, 20, ACCENT if n == HERE else 0x38424F)
            screen.text(right + 4, y + 2, str(n), 0xFFFFFF)
            self.boxes.append((right, right + width, n))
            right -= 2
        return right

    def bar_places(self):
        """Where the keyboard layout and the clock begin."""
        clock = WIDTH - 12 - len(self.clock) * 8
        return clock - 48, clock

    def show_clock(self):
        """The time as text, with the day: "Sat 26 Dec  14:05"."""
        day, clock = time.strftime("%a %d %b|" + self.clock_format).split("|")
        clock = day.replace(" 0", " ") + "  " + (clock if self.clock_format == "%H:%M" else clock.lstrip("0"))
        if clock != self.clock:
            self.clock = clock
            self.damage_bar()

    def open_calendar(self):
        for w in self.windows:
            if w.name == "Calendar":
                if w.desktop != HERE:
                    self.send(w, HERE)
                    return self.focus(w)
                return self.close(w) if w is self.active() else self.focus(w)
        start("/apps/calendar.py", str(WIDTH), str(BAR + 6))

    def draw_menu(self):
        for menu in self.menus:
            x0, y0, x1, y1 = menu.area()
            screen.fill(x0, y0, x1 - x0, y1 - y0, 0x2A3340)
            frame(x0, y0, x1 - x0, y1 - y0, 0x59616C)
            for i, (label, action) in enumerate(menu.items):
                y = y0 + 4 + i * menu.row
                if i == menu.at:
                    screen.fill(x0 + 1, y, x1 - x0 - 2, menu.row, ACCENT)
                y += (menu.row - 24) // 2
                screen.text(x0 + 12, y + 4, label, 0xFFFFFF)
                if isinstance(action, list):        # a menu of its own
                    for n in range(5):
                        screen.fill(x1 - 16 + n, y + 8 + n, 1, 9 - 2 * n, 0xFFFFFF)

    # ---- the menu ----
    def show_menu(self, items, x, y):
        """items: [(label, action)]; the action is a function, or the list of items of another menu."""
        self.menus = [Menu(items, x, y, 200 if y == BAR else 100)]
        self.damage_bar()
        self.damage(*self.menus[0].area())

    def programs(self, folder):
        """The items for a folder of programs; a folder in it is a menu beside this one."""
        items, menus = [], []
        try:
            for name in sorted(os.listdir(folder), key=lambda n: n.lower()):
                path = f"{folder}/{name}"
                label = name.replace(".py", "").replace("_", " ")
                label = label[:1].upper() + label[1:]
                if name.endswith(".py"):
                    items.append((label, Start(path)))
                elif name[0] not in "._" and folder == "/apps" and os.path.isdir(path):
                    inside = self.programs(path)
                    if inside:
                        menus.append((label, inside))
        except OSError:
            pass
        return items[:26] + menus[:4]

    def open_menu(self):
        if RIO:
            return self.rio_menu(None, *self.mouse)
        self.show_menu(self.programs("/apps") + [("Terminal", self.open_terminal), ("Show desktop", self.show_desktop), ("Text screen (F12)", leave), ("Power off", self.power_off)], 0, BAR)

    def mark_menu(self, menu, at, enter=False):
        """Marks an item, and opens the menu that belongs to it."""
        for other in self.menus[self.menus.index(menu) + 1:]:
            self.damage(*other.area())
            self.menus.remove(other)
        menu.at = at
        x0, y0, x1, _ = menu.area()
        self.damage(*menu.area())
        if at >= 0 and isinstance(menu.items[at][1], list):
            new = Menu(menu.items[at][1], x1 - 1, y0 + at * menu.row, 100)
            if new.area()[0] < x1 - 1:              # no room at the right
                new.x = max(x0 - (new.area()[2] - new.area()[0]) + 1, 0)
            new.at = 0 if enter else -1
            self.menus.append(new)
            self.damage(*new.area())

    def menu_under(self, x, y):
        """(menu, item) at a place on the screen; item -1: its edge. None: beside all of them."""
        for menu in reversed(self.menus):
            x0, y0, x1, y1 = menu.area()
            if x0 <= x < x1 and y0 <= y < y1:
                return menu, (y - y0 - 4) // menu.row if y0 + 4 <= y < y1 - 4 else -1
        return None

    def let_go(self, x, y):
        """The button that opened a menu is up: this chooses, as in Plan 9. After only a click the menu stays, for another one."""
        (x0, y0, when), self.held = self.held, None
        self.move(x, y)
        far, long = abs(x - x0) + abs(y - y0), time.ticks_diff(time.ticks_ms(), when)
        if not self.menus or far < 12 and long < 400 or far <= 4 and not self.menus[0].ready:
            return
        under = self.menu_under(x, y)
        if not under:
            self.close_menu()
        elif under[1] >= 0 and not isinstance(under[0].items[under[1]][1], list):
            self.close_menu()
            under[0].items[under[1]][1]()

    def menu_by_key(self):
        """The menu of the right button, where the keyboard is: at the selected line, or the cursor."""
        w = self.active()
        if not w:
            if RIO:
                self.rio_menu(None, *self.mouse)
            else:
                self.press(WIDTH // 2, HEIGHT // 2, right=True)
        else:
            x, y = 0, 0
            part = w.focus
            if part:
                x0, y0, x1, y1 = part.area
                cursor = [number(n, -1, 1 << 20) for n in part.get("cursor", "").split()]
                x, y = (x0 + x1) // 2, (y0 + y1) // 2
                if part.kind == "list":
                    row = min(part.selected() - {-1}, default=0)
                    if 0 <= row < len(part.lines):
                        self.show_list_row(part, row)
                    x, y = x0 + 40, y0 + 2 + part.head() + max(row - part.scroll, 0) * ROW + ROW // 2
                elif part.kind == "field":
                    row, column = part.cursor_place()
                    x, y = x0 + 6 + (column - part.scroll_x) * 8, y0 + 12 + (row - part.scroll) * 16
                elif part.kind == "page" and len(cursor) == 2 and min(cursor) >= 0:
                    x, y = x0 + PAGE + cursor[1] * 8, y0 + PAGE + cursor[0] * 16 + 8
                elif part.kind == "drawing" and len(cursor) == 3:
                    x, y = x0 + cursor[0], y0 + cursor[1] - part.offset() + 8
                x, y = max(x0 + 1, min(x, x1 - 2)), max(y0 + 1, min(y, y1 - 2))
            x, y = max(0, min(x + w.x + EDGE, WIDTH - 1)), max(BAR, min(y + w.y + w.top, HEIGHT - 1))
            self.press(x, y, right=True)
            self.grab = None
            if RIO and not self.menus:
                self.rio_menu(w, x, y)
        if self.menus:
            self.mark_menu(self.menus[0], 0)

    def show_list_row(self, part, row):
        before = part.scroll
        part.show_row(row)
        if part.scroll != before:
            self.damage_part(part)

    def menu_key(self, k):
        menu = self.menus[-1]
        n = len(menu.items)
        if k == 27 or k == planpi.LEFT:
            if len(self.menus) > 1:
                self.mark_menu(self.menus[-2], -1 if k == 27 else self.menus[-2].at)
                if k != 27:                         # the item stays marked, but its menu closes
                    self.damage(*self.menus.pop().area())
            elif k == 27:
                self.close_menu()
        elif k in (planpi.UP, planpi.DOWN):
            if len(self.menus) > 1 and menu.at < 0:     # opened while going through the first one
                menu = self.menus[-2]
                n = len(menu.items)
            self.mark_menu(menu, (max(menu.at, 0 if k == planpi.UP else -1) + (1 if k == planpi.DOWN else -1)) % n)
        elif printable(k):                          # the next one that begins with this letter
            if len(self.menus) > 1 and menu.at < 0:
                menu = self.menus[-2]
                n = len(menu.items)
            for i in range(1, n + 1):
                at = (menu.at + i) % n
                if menu.items[at][0][:1].lower() == chr(k).lower():
                    self.mark_menu(menu, at)
                    break
        elif k in (10, 13, planpi.RIGHT):
            if len(self.menus) > 1 and menu.at < 0:
                menu.at = 0
                self.damage(*menu.area())
            elif menu.at >= 0:
                action = menu.items[menu.at][1]
                if isinstance(action, list):
                    self.mark_menu(menu, menu.at, True)
                elif k != planpi.RIGHT:
                    self.close_menu()
                    action()

    def close_menu(self):
        for menu in self.menus:
            self.damage(*menu.area())
        self.damage_bar()
        self.menus = []

    def open_terminal(self):
        for w in self.windows:
            if w.name == "Terminal":
                return self.focus(w)
        make_terminal()

    def fit_terminal(self, w):
        """Gives the text console the size of its window."""
        for part in w.children:
            if part.kind == "terminal":
                x0, y0, x1, y1 = part.area
                size = (x1 - x0) // CELL_W, (y1 - y0) // CELL_H
                if size != self.console and not w.minimized:
                    self.console = size
                    screen.console_size(*size)
                    part.band, part.view = (0, 0), None         # the rows are others now
                    self.damage_part(part)

    def terminal_mark(self, part, a, b):
        band = (min(a, b), max(a, b))
        if band != part.band:
            part.band = band
            self.damage_part(part)

    def terminal_key(self, part, k):
        """Copying, pasting and scrolling; every other key goes to the shell or its program."""
        base, positioned = k & ~planpi.SHIFT, screen.console_place()[4]
        marked = part.band[0] < part.band[1]
        if k == 3 | planpi.SHIFT or k == planpi.CTRL | planpi.INSERT or k == 3 and marked:
            if marked:
                self.copy(screen.console_text(*part.band))
                self.terminal_mark(part, 0, 0)
        elif k in (22 | planpi.SHIFT, planpi.SHIFT | planpi.INSERT) or k == 22 and not positioned:
            self.terminal_paste(part)
        elif k & planpi.SHIFT and base in (planpi.PAGE_UP, planpi.PAGE_DOWN) and not positioned:
            part.terminal_scroll((1 - screen.console_place()[1]) * (1 if base == planpi.PAGE_UP else -1))
            self.damage_part(part)
        else:
            self.terminal_mark(part, 0, 0)
            if part.view is not None:
                part.view = None
                self.damage_part(part)
            screen.type(k)

    def terminal_paste(self, part):
        try:
            with open("/clipboard") as f:
                text = f.read(65536)
        except (OSError, UnicodeError):                         # nothing, or a picture
            return
        text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ").rstrip("\n")
        text = "".join(c for c in text if c >= " " and not "\x7f" <= c < "\xa0" or c == "\n")     # nothing that acts as a key
        self.terminal_mark(part, 0, 0)
        part.view = None
        self.damage_part(part)
        if "\n" in text and not screen.console_place()[4]:      # each line would be run at once: a page may have put something there
            w, lines = part.window, text.count("\n") + 1
            self.show_menu([(f"Paste {lines} lines, with Enter between them", lambda: screen.paste(text)),
                            ("Paste as one line", lambda: screen.paste(" ".join(text.split("\n")))), ("Cancel", lambda: None)],
                           w.x + EDGE + part.area[0] + 40, w.y + w.top + part.area[1] + 40)
        elif text:
            screen.paste(text)

    # ---- the plumber: opens what a text is about ----
    def plumbing(self, w, part, x, y):
        """What the rules in /home/settings/plumber have for a place in a part, or None."""
        # A program with limits, in a space or on another machine may show any text, and names of files
        # mean something else there. Only rules that say so are for them.
        trusted = not (w.machine() or w.get("space") or planpi.owner(w.path))
        try:
            to = part.drawing().hand(x, y + part.offset()) if part.kind == "drawing" else None
            if to:
                from urllib.parse import urljoin
                found = plumbing.find(urljoin(part.get("base", ""), to), 0, None, trusted)
                if found and found.args[0] == "/apps/browser.py":
                    found.label = "Open in a new window"
                return found
            there = part.text_at(x, y)
            if not there:
                return None
            base = screen.shell_folder() if part.kind == "terminal" else os.path.dirname(w.get("file", "")) or None
            return plumbing.find(*there, base, trusted)
        except (ValueError, OSError, MemoryError):
            return None

    def open_found(self, found):
        """Starts the program, or goes to the window where it shows that already."""
        name = os.path.basename(found.args[0])
        if found.same or found.file:
            pids = [t[0] for t in planpi.tasks() if t[1] == name]
            for w in reversed(self.windows):
                if (w.pid() in pids and not (w.machine() or w.get("space") or planpi.owner(w.path))
                        and (found.same or w.get("file") == found.file)):
                    self.focus(w)
                    w.tell("again " + " ".join(found.args[2 if found.file else 1:]).replace("\n", " "))     # what else it would get
                    return
        start(*found.args)

    def plumb(self, x, y, everywhere):
        """A click that opens. Returns whether it did. everywhere: also where such a click has another meaning."""
        if y < BAR or self.menus or self.switch or self.mode or self.placing or self.launcher:
            return False
        for w in reversed(self.windows):
            if w.holds(x, y):
                part = w.child_at(x - w.x - EDGE, y - w.y - w.top)
                if not part or not everywhere and part.kind not in ("terminal", "page", "drawing", "field"):
                    return False
                if "act" in part.properties:        # its program knows better what is there
                    self.focus(w)
                    w.tell(f"act {x - w.x - EDGE - part.area[0]} {y - w.y - w.top - part.area[1]} {inner_name(part)}")
                    return True
                found = self.plumbing(w, part, x - w.x - EDGE - part.area[0], y - w.y - w.top - part.area[1])
                if found:
                    self.open_found(found)
                return bool(found)
        return False

    def terminal_menu(self, part):
        items = []
        if part.band[0] < part.band[1]:
            items.append(("Copy", lambda: self.terminal_key(part, 3 | planpi.SHIFT)))
        items.append(("Paste", lambda: self.terminal_key(part, 22 | planpi.SHIFT)))
        items.append(("Select all", lambda: self.terminal_all(part)))
        return items

    def terminal_all(self, part):
        columns, rows, first, past, _ = screen.console_place()
        a, b = (first - past) * columns, (first + rows) * columns
        while b - columns > a and not screen.console_text(b - columns, b):      # not the empty rows at the end
            b -= columns
        self.terminal_mark(part, a, b)

    # ---- the mouse ----
    def focus(self, w):
        if w.desktop != HERE:
            self.go(w.desktop)
        if w.minimized:
            self.minimize(w, False)
        if w is not self.windows[-1]:
            self.windows.remove(w)
            self.windows.append(w)

    def minimize(self, w, yes=True):
        w.write(minimized="yes" if yes else None)
        self.rearrange(w)
        self.order()
        if yes and self.grab and self.grab[1] is w:
            self.grab = None

    def maximize(self, w, yes=None):
        """Makes a window fill the screen, or gives it its size back."""
        if not w.resizable() or yes is w.maximized:
            return
        w.write(maximized=None if w.maximized else "yes", inside=None if w.maximized else "%d %d" % whole(w.top))
        self.rearrange(w)
        w.tell(f"resize {w.width} {w.height}")

    def show_desktop(self):
        """Minimizes all windows of this desktop; if they are, brings back those that this has minimized."""
        shown = [w for w in self.windows if not w.hidden]
        if shown:
            self.put_away[HERE] = [w.name for w in shown]
            for w in shown:
                self.minimize(w)
        else:
            names = {w.name: w for w in self.windows if w.desktop == HERE}
            for name in self.put_away.get(HERE, ()):
                if name in names:
                    self.focus(names[name])

    # ---- virtual desktops ----
    def first_desktop(self):
        """After F12, or if this program was stopped: the desktop as it was; but the first one if nothing is left there."""
        global HERE
        HERE = 1
        try:
            with open(HERE_FILE) as f:
                n = number(f.read(20).strip(), 1)
            for name in os.listdir(ROOT):
                if name[0] != "." and parse(read(f"{ROOT}/{name}") or "")[0].get("desktop") == str(n) and 1 <= n <= DESKTOPS:
                    HERE = n
            if n != HERE:
                with open(HERE_FILE, "w") as f:
                    f.write(f"{HERE}\n")
        except (OSError, UnicodeError):
            pass
        self.seen_here = planpi.changes(HERE_FILE)

    def look_desktop(self):
        """Another number in the file."""
        seen = planpi.changes(HERE_FILE)
        if seen == self.seen_here:
            return
        self.seen_here = seen
        try:
            with open(HERE_FILE) as f:
                n = number(f.read(20).strip(), 0)
        except (OSError, UnicodeError):
            return
        if 1 <= n <= DESKTOPS:
            self.go(n)

    def used(self):
        """The numbers of the desktops that have windows, and of this one."""
        return {w.desktop for w in self.windows} | {HERE}

    def go(self, n):
        """Shows another desktop."""
        global HERE
        if n == HERE:
            return
        self.stop()
        if self.menus:
            self.close_menu()
        HERE = n
        self.order()
        self.damage(0, 0, WIDTH, HEIGHT)
        try:
            with open(HERE_FILE, "w") as f:
                f.write(f"{n}\n")
        except OSError:
            pass                                # no room: then only this program knows
        self.seen_here = planpi.changes(HERE_FILE)
        self.show_overview()

    def show_overview(self, yes=True):
        """The ten numbers in the middle of the screen, for a moment; no longer when something is typed or pressed."""
        if yes or self.overview is not None:
            self.overview = time.ticks_add(time.ticks_ms(), 1200) if yes else None
            self.damage(*self.overview_area())

    def overview_area(self):
        return WIDTH // 2 - 268, HEIGHT // 2 - 34, WIDTH // 2 + 268, HEIGHT // 2 + 34

    def draw_overview(self):
        x0, y0, x1, y1 = self.overview_area()
        screen.fill(x0, y0, x1 - x0, y1 - y0, 0x2A3340)
        frame(x0, y0, x1 - x0, y1 - y0, 0x8A93A0)
        used = self.used()
        for n in range(1, DESKTOPS + 1):        # this one blue, those with windows grey, the empty ones dark
            x = x0 + 10 + (n - 1) * 52
            screen.fill(x, y0 + 10, 48, 48, ACCENT if n == HERE else 0x59616C if n in used else 0x38424F)
            large(x + (24 - 6 if n < 10 else 24 - 14), y0 + 24, str(n), 4, 0xFFFFFF if n in used else 0x8A93A0)

    def send(self, w, n):
        """Moves a window to another desktop; this one stays."""
        if w.desktop == n:
            return
        if self.grab and self.grab[1] is w:
            self.grab = None
            self.show_outline(None)
        self.damage_window(w)
        w.desktop = n
        w.write(desktop=n if n != 1 else None)
        self.rearrange(w)
        self.damage_window(w)
        self.damage_bar()
        self.order()
        if RIO and w.hidden:
            self.say(f"{fit(w.title(), 40)}: now on desktop {n}", 1.5)

    def go_beside(self, k):
        """Super and an arrow: the nearest window in that direction; behind the last one, from the other side again."""
        w = self.active()
        others = [o for o in self.windows if not o.hidden and o is not w]
        if not others:
            return
        if not w:
            return self.focus(others[-1])
        def places(o):
            """How far it is in that direction, and how far beside it."""
            x, y = 2 * (o.x - w.x) + o.width - w.width, 2 * (o.y - w.y) + o.height - w.height
            return {planpi.LEFT: (-x, abs(y)), planpi.RIGHT: (x, abs(y)), planpi.UP: (-y, abs(x)), planpi.DOWN: (y, abs(x))}[k]
        ahead = [o for o in others if places(o)[0] > 0]
        if ahead:
            self.focus(min(ahead, key=lambda o: places(o)[0] + 2 * places(o)[1]))
        else:                                   # of those at the same place the lowest, so that all have their turn
            self.focus(min(others, key=lambda o: places(o)[0]))

    def stop(self):
        """Ends whatever waits for the mouse or the keyboard."""
        if self.placing:
            self.end_place(False)
        if self.launcher:
            self.close_launcher()
        self.grab = self.switch = self.mode = None

    # ---- Super+D: open an application ----
    def open_launcher(self):
        def flat(items, front=""):
            for label, action in items:
                if isinstance(action, list):
                    yield from flat(action, front + label + ": ")
                else:
                    yield front + label, action
        items = list(flat(self.programs("/apps"))) + [("Terminal", self.open_terminal)]
        self.stop()
        self.launcher = Launcher(sorted(items, key=lambda i: i[0].lower()))
        self.damage(*self.launcher.area())

    def close_launcher(self, action=None):
        self.damage(*self.launcher.area())
        self.launcher = None
        if action:
            action()

    def launcher_key(self, k):
        self.damage(*self.launcher.area())
        what = self.launcher.key(k)
        if what is not None:
            self.close_launcher(self.launcher.found[self.launcher.at][1] if what else None)

    # ---- Super+R and Super+M: another size or place, with the arrows or the mouse ----
    def place(self, what):
        w = self.active()
        if not w:
            return
        if what == "Resize" and not w.resizable():
            return self.say("This window can't have another size", 3)
        self.stop()
        filled = w.maximized
        self.maximize(w, False)
        self.placing = [what, w, (w.x, w.y, w.width, w.height), self.mouse, filled, (w.x, w.y)]
        self.place_by(0, 0)

    def place_by(self, dx, dy):
        what, w, (x, y, width, height) = self.placing[:3]
        if what == "Move":
            x, y = max(40 - width, min(x + dx, WIDTH - 40)), max(BAR, min(y + dy, HEIGHT - GRIP))
        else:
            most = whole(w.top)
            width, height = max(60, min(width + dx, most[0])), max(20, min(height + dy, most[1]))
        self.damage(*self.placing_area())
        self.placing[2] = x, y, width, height
        self.damage(*self.placing_area())
        if what == "Move" and not RIO:          # as with the mouse: there the window moves, in rio only its edge
            self.damage_window(w)
            w.x, w.y = x, y
            self.damage_window(w)
        self.show_outline((x, y, x + width + 2 * EDGE, y + w.top + height + EDGE))

    def placing_area(self):
        """The sign in the middle of the window; all of it can be seen if the window is partly outside."""
        w, (x, y, width, height) = self.placing[1:3]
        x = max(0, min(x + EDGE + width // 2 - 116, WIDTH - 232))
        y = max(BAR, min(y + (w.top + height + EDGE) // 2 - 56, HEIGHT - 112))
        return x, y, x + 232, y + 112

    def draw_placing(self):
        """Says what the arrows do now."""
        x0, y0, x1, y1 = self.placing_area()
        what, _, (x, y, width, height) = self.placing[:3]
        screen.fill(x0, y0, x1 - x0, y1 - y0, 0x2A3340)
        frame(x0, y0, x1 - x0, y1 - y0, 0x8A93A0)
        middle = (x0 + x1) // 2
        for i in range(10):                     # the four arrows, around what is done
            screen.fill(middle - i, y0 + 8 + i, 2 * i + 1, 1, 0xFFFFFF)
            screen.fill(middle - i, y0 + 65 - i, 2 * i + 1, 1, 0xFFFFFF)
            screen.fill(x0 + 40 + i, y0 + 36 - i, 1, 2 * i + 1, 0xFFFFFF)
            screen.fill(x1 - 41 - i, y0 + 36 - i, 1, 2 * i + 1, 0xFFFFFF)
        for text, at, ink in ((what.upper(), 20, 0xFFFFFF), (f"{x}, {y}" if what == "Move" else f"{width} x {height}", 36, 0xC0C8D0),
                              ("arrows, Shift: a little", 72, 0xC0C8D0), ("Enter: done   Esc: back", 90, 0xC0C8D0)):
            screen.text(middle - len(text) * 4, y0 + at, text, ink)

    def place_key(self, k):
        step = 4 if k & planpi.SHIFT else 24
        k &= ~(planpi.SHIFT | planpi.CTRL)
        steps = {planpi.LEFT: (-step, 0), planpi.RIGHT: (step, 0), planpi.UP: (0, -step), planpi.DOWN: (0, step)}
        if k in steps:
            self.place_by(*steps[k])
        elif k in (10, 13, 27):
            self.end_place(k != 27)

    def end_place(self, done):
        self.damage(*self.placing_area())
        (what, w, (x, y, width, height), _, filled, before), self.placing = self.placing, None
        self.show_outline(None)
        if w not in self.windows:
            return
        if done and what == "Resize" and (width, height) != (w.width, w.height):
            self.put(w, x, y, width, height)
        elif what == "Move" and (x, y) != before:
            self.damage_window(w)
            if done:
                w.write(x=x, y=y)
                self.rearrange(w)
            else:
                w.x, w.y = before
            self.damage_window(w)
        if not done and filled:
            self.maximize(w, True)

    # ---- Alt+Tab ----
    def switch_key(self, k):
        """Tab goes on to the next window, the last one used first; letting go of Alt takes it."""
        if k == planpi.ALT:
            if self.switch:
                windows, at = self.switch
                self.end_switch()
                if windows[at] in self.windows:
                    self.focus(windows[at])
            return
        if self.switch:
            windows, at = self.switch
        else:
            windows = [w for w in reversed(self.windows) if not w.hidden] + [w for w in reversed(self.windows) if w.minimized and w.desktop == HERE]
            at = 0 if self.active() or k & planpi.SHIFT else -1
        if windows:
            self.switch = windows, (at + (-1 if k & planpi.SHIFT else 1)) % len(windows)
            self.damage(*self.switch_area())

    def end_switch(self):
        self.damage(*self.switch_area())
        self.switch = None

    def switch_area(self):
        h = min(len(self.switch[0]), 24) * 24 + 16
        return WIDTH // 2 - 180, (HEIGHT - h) // 2, WIDTH // 2 + 180, (HEIGHT + h) // 2

    def draw_switch(self):
        x0, y0, x1, y1 = self.switch_area()
        windows, at = self.switch
        first = max(0, at - 23)
        screen.fill(x0, y0, x1 - x0, y1 - y0, 0x2A3340)
        frame(x0, y0, x1 - x0, y1 - y0, 0x8A93A0)
        for i, w in enumerate(windows[first:first + 24]):
            y = y0 + 8 + i * 24
            if first + i == at:
                screen.fill(x0 + 8, y, x1 - x0 - 16, 24, ACCENT)
            screen.text(x0 + 18, y + 4, fit(w.title(), 40), 0x98A2B0 if w.minimized and first + i != at else 0xFFFFFF)

    def focus_part(self, w, part):
        if w.focus is not part:
            if w.focus:
                self.damage_part(w.focus)
            w.focus = part
            w.take_cursor(part)
            w.focus_name = inner_name(part)
            changed = w.changed
            w.write(focus=w.focus_name)
            w.changed = changed
            page = part.parent
            if page and page.scrolls():             # make sure that it can be seen
                y0, y1 = part.area[1] - page.area[1], part.area[3] - page.area[1]
                if y0 < 0 or y1 > page.area[3] - page.area[1]:
                    self.scroll_page(w, page, page.scroll + y0 // page.step() - 64 // page.step())
            self.damage_part(part)

    # ---- copying: here, so that a program needn't see or change what is copied ----
    def mark(self, part, a, b):
        area = part.mark(a, b)
        if area:
            self.damage_part(part, area)

    def copy(self, text):
        try:
            planpi.replace("/clipboard", None, text.replace("\xa0", " "))
        except OSError:
            pass                                # no room

    def copy_link(self, part, to):
        from urllib.parse import urljoin
        try:
            to = urljoin(part.get("base", ""), to)
        except ValueError:
            pass                                # as it is
        self.copy(to)

    def picture_action(self, w, part, i, x, y, copy):
        """A line of a picture's menu. If the user has read "Copy" there, the program may for a while put one picture on the clipboard: the file "copied" in this part."""
        file = part.path + "/copied"
        self.copying = (file, planpi.changes(file), time.ticks_ms()) if copy else None
        w.tell(f"picture {i} {x} {y} {inner_name(part)}")

    def save_for(self, w):
        """A program that may not write where the user wants asks for it: /bin/saveas.py lets the user choose. One at a time."""
        if w.machine() or w.get("space"):
            return                              # the files here aren't its files
        pid = planpi.owner(w.path)
        try:
            with open(f"/proc/{pid}/limits") as f:
                if "windows: private" in f.read():
                    return                      # nobody else can see what it has there
        except OSError:
            pass
        name = planpi.take(w.path + "/save as")
        if name is None:
            return
        asking = self.saving.get(w.path)
        if asking and planpi.running(asking):
            try:
                os.remove(w.path + "/.save as")
                planpi.replace(w.path + "/saved as", None, "Not saved: choose first where the other file goes")
            except OSError:
                pass
            for other in self.windows:
                if other.pid() == asking:
                    self.focus(other)
            return
        try:
            self.saving[w.path] = planpi.spawn("/bin/saveas.py", w.path, name[:300])
        except (OSError, ValueError) as e:
            planpi.replace(w.path + "/saved as", None, f"Not saved: {e}")

    def take_copied(self):
        file, seen, since = self.copying
        if time.ticks_diff(time.ticks_ms(), since) > 20000:
            self.copying = None
        elif planpi.changes(file) not in (0, seen):
            self.copying = None
            try:
                if os.stat(file).st_size <= 6 << 20:
                    with open(file, "rb") as f:
                        data = f.read()
                    if data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff" or data[:4] == b"GIF8":
                        planpi.replace("/clipboard", None, data)
            except (OSError, MemoryError):
                pass                            # no room

    def field_action(self, w, part, k):
        self.focus_part(w, part)
        if k != 22:
            part.whole, part.cursor = True, len(part.text)
        if k == 1:
            self.damage_part(part)
        else:
            self.edit(w, part, k)

    def copy_menu(self, w, part, x, y):
        """What the right button offers for text, at a place in the part."""
        if part.kind == "field":
            keys = (("Cut", 24), ("Copy", 3), ("Paste", 22), ("Select all", 1))
            return [(label, lambda k=k: self.field_action(w, part, k)) for label, k in keys if k in (22, 1) or part.get("secret") != "yes"]
        if part.kind == "terminal":
            return self.terminal_menu(part)
        if not part.copies():
            return []
        items, d = [], part.drawing()
        labels = part.get("picture_menu")
        if labels and part.picture_at(x, y + part.offset()):
            for i, label in enumerate(labels.split("|")[:8]):
                items.append((label.strip(), lambda i=i, copy=label.strip()[:4] == "Copy": self.picture_action(w, part, i, x, y + part.offset(), copy)))
        to = d.hand(x, y + part.offset())
        if part.marked:
            items.append(("Copy", lambda text=part.marked[2]: self.copy(text)))
        if to:
            items.append(("Copy link address", lambda: self.copy_link(part, to)))
        items.append(("Select all", lambda: self.mark(part, 0, len(part.text.encode()))))
        return items

    def point(self):
        """The pointer is a hand over what can be clicked on in a drawing, and in rio a target where it waits for a window, a cross where one draws, and a box while one moves."""
        hand, (x, y) = 0, self.mouse
        if self.outline and not self.placing and not (self.grab and self.grab[0] in ("move", "side")):
            self.show_outline(None)             # the window has gone meanwhile
        if self.mode:
            hand = 2 if self.mode[0] == "New" or self.mode[1] in self.windows and self.mode[0] == "Resize" or self.grab else 3
        elif RIO and self.grab and self.grab[0] == "move":
            hand = 4
        elif not self.grab and not self.menus and y >= BAR:
            for w in reversed(self.windows):
                if w.holds(x, y):
                    part = w.child_at(x - w.x - EDGE, y - w.y - w.top)
                    if part and part.kind == "drawing":
                        hand = part.drawing().hand(x - w.x - EDGE - part.area[0], y - w.y - w.top - part.area[1] + part.offset()) is not None
                    break
        if hand != self.hand:
            self.hand = hand
            screen.pointer(int(hand))

    def scroll_page(self, w, page, row):
        if page.scroll_to(row):
            x0, y0, x1, y1 = page.area
            page.layout(x0, y0, x1 - x0, y1 - y0)
            self.damage_part(page)
            w.tell(f"scroll {page.scroll} {inner_name(page)}")

    def page_key(self, w, page, k):
        """Whether the key scrolls the page."""
        step = page.step()
        rows, some = (page.area[3] - page.area[1] - 32) // step, 32 // step
        to = {planpi.UP: page.scroll - some, planpi.DOWN: page.scroll + some, planpi.PAGE_UP: page.scroll - rows, planpi.PAGE_DOWN: page.scroll + rows,
              32: page.scroll + rows, planpi.HOME: 0, planpi.END: page.long()}
        if k in to:
            self.scroll_page(w, page, to[k])
        return k in to

    # ---- the administrator ----
    def look_question(self):
        now = screen.question()
        if (now and now[0]) == (self.question and self.question.number):
            return
        self.question = Question(*now) if now else None
        if now:
            self.close_menu()
            self.stop()
        self.damage(0, 0, WIDTH, HEIGHT)

    def reply(self, yes):
        """True: with what is typed, False: no."""
        q = self.question
        if yes:
            q.note = "One moment..."
            self.damage(*q.area())
            self.redraw()
            done = q.answer()
        else:
            screen.answer(q.number, None, None)
            done = True
        self.damage(*q.area())
        if done:
            self.question = None
            self.damage(0, 0, WIDTH, HEIGHT)

    def press_question(self, x, y):
        fields, buttons = self.question.places()
        for i, area in enumerate(fields):
            if area[0] <= x < area[2] and area[1] <= y < area[3]:
                self.question.at = i
                self.damage(*self.question.area())
        for i, area in enumerate(buttons):
            if area[0] <= x < area[2] and area[1] <= y < area[3]:
                return self.reply(i == 0)

    def press(self, x, y, mods=0, right=False):
        self.show_overview(False)
        if self.switch:
            self.end_switch()
        if self.placing:
            return self.end_place(not right)
        if self.launcher:
            at = self.launcher.item_at(x, y)
            return self.close_launcher(self.launcher.found[at][1] if at is not None else None)
        if self.menus:
            under = self.menu_under(x, y)
            action = under[0].items[under[1]][1] if under and under[1] >= 0 else None
            if isinstance(action, list):
                if under[0] is self.menus[-1]:
                    self.mark_menu(*under)
                return
            self.close_menu()
            if right and isinstance(action, Start):
                self.show_menu([("Run", action), ("Run as administrator", lambda: start("/bin/sudo.py", action.path))], x, y)
            elif action:
                action()
            return
        if y < BAR:
            if x < 72:
                self.open_menu()
            layout_x, clock_x = self.bar_places()
            for x0, x1, n in self.boxes:
                if x0 <= x < x1:
                    return self.go(n)
            if x >= clock_x - 6:
                self.open_calendar()
            elif x >= layout_x:
                names = planpi.layouts()
                planpi.layout(names[(names.index(planpi.layout()) + 1) % len(names)])
            for x0, x1, w in self.tabs:
                if x0 <= x < x1 and w in self.windows:
                    if w is self.active():
                        self.minimize(w)
                    else:
                        self.focus(w)
            return
        if self.mode:
            return self.rio_act(x, y)
        for w in reversed(self.windows):
            if w.holds(x, y):
                break
        else:
            if RIO and not right and y >= HEIGHT - 28:
                for x0, x1, n in self.boxes:
                    if x0 <= x < x1:
                        return self.go(n)
            if right and RIO:
                self.rio_menu(None, x, y)
                menu = self.menus[0]            # what was chosen last is under the pointer
                x0, y0, x1, _ = menu.area()
                at = next(i for i, (label, _) in enumerate(menu.items) if label == self.last)
                self.damage(*menu.area())
                menu.x, menu.y, menu.ready = x - (x1 - x0) // 2, y - 4 - menu.row // 2 - at * menu.row, True
                self.damage(*menu.area())
                self.move(x, y)
            elif right:
                self.show_menu([("Change background", lambda: start("/apps/Settings/background.py")),
                                ("General settings", lambda: start("/apps/Settings/general_settings.py")),
                                ("Terminal", self.open_terminal), ("Show desktop", self.show_desktop),
                                ("Change to rio", lambda: settings.change("environment", "rio"))], x, y)
            return
        self.focus(w)
        ix, iy = x - w.x - EDGE, y - w.y - w.top   # inside the window
        if RIO and w.side(ix, iy):
            self.rio_edge(w, x, y, w.side(ix, iy), right)
        elif right:
            part = w.child_at(ix, iy) if iy >= 0 else None
            if part and part.kind == "list":
                self.press_part(w, part, ix - part.area[0], iy - part.area[1], mods, True)
            items = self.copy_menu(w, part, ix - part.area[0], iy - part.area[1]) if part else []
            acts = part and part.get("act")
            found = self.plumbing(w, part, ix - part.area[0], iy - part.area[1]) if part and not acts else None
            opens = [(found.label, lambda: self.open_found(found))] if found else []
            if acts:
                opens = [(acts, lambda: w.tell(f"act {ix - part.area[0]} {iy - part.area[1]} {name}"))]
            if items:
                items = opens + items
                self.focus_part(w, part)
                self.show_menu(items, x, y)
                return
            while part and "menu" not in part.properties:
                part = part.parent
            if part and part.kind != "window":
                name = inner_name(part)
                labels = part.get("menu").split("|")
                self.show_menu(opens + [(label.strip(), lambda i=i: w.tell(f"menu {i} {name}")) for i, label in enumerate(labels)], x, y)
        elif iy < 0:
            button = w.button_at(ix)
            again = self.clicked(w, 0)
            if button == "close":
                self.close(w)
            elif button == "minimize":
                self.minimize(w)
            elif button == "maximize" or again:
                self.maximize(w)
            elif not w.maximized:
                self.grab = "move", w, x - w.x, y - w.y
        elif w.resizable() and not w.maximized and not RIO and ix >= w.width - 12 and iy >= w.height - 12:
            self.grab = "resize", w, w.width - x, w.height - y
        else:
            part = w.child_at(ix, iy)
            if part:
                self.press_part(w, part, ix - part.area[0], iy - part.area[1], mods)

    def clicked(self, thing, row):
        """Whether this click is the second of a double click."""
        now = time.ticks_ms()
        again = self.last_click[1:] == (thing, row) and time.ticks_diff(now, self.last_click[0]) < 500
        self.last_click = (0, None, -1) if again else (now, thing, row)
        return again

    def press_part(self, w, part, x, y, mods=0, right=False):
        if part.kind in FOCUSABLE:
            self.focus_part(w, part)
        if part.kind == "button" and "drop" in part.properties:
            name = inner_name(part)
            self.show_menu([(label.strip(), lambda i=i: w.tell(f"menu {i} {name}")) for i, label in enumerate(part.get("drop").split("|"))],
                           w.x + EDGE + part.area[0], w.y + w.top + part.area[3])
        elif part.kind == "button":
            part.pressed = True
            self.damage_part(part)
            self.grab = "button", w, part
        elif part.kind == "terminal" and not right:
            at = part.terminal_at(x, y)
            if self.clicked(part, 0):
                part.origin, end = part.terminal_word(x, y)
                self.terminal_mark(part, part.origin, end)
                return
            if mods & planpi.SHIFT and part.band[0] < part.band[1]:
                self.terminal_mark(part, part.origin, at)
            else:
                part.origin = at
                self.terminal_mark(part, 0, 0)
            self.grab = "terminal", w, part, x, y
        elif part.copies() and not right:       # it is told of a click only when the button is up and nothing was marked
            d, y = part.drawing(), y + part.offset()
            at = d.at(x, y)
            if self.clicked(part, 0) and d.hand(x, y) is None and at >= 0:
                part.origin, end = d.word(at)
                self.mark(part, part.origin, end)
                return
            if mods & planpi.SHIFT and at >= 0:
                self.mark(part, part.origin, at)
            else:
                part.origin = at
                self.mark(part, 0, 0)
            self.grab = "mark", w, part, x, y
        elif part.kind in ("picture", "page", "drawing") and not right:
            w.tell(f"press {x} {y + (part.scroll * part.step() if part.scrolls() else 0)} {inner_name(part)}")
            self.grab = "picture", w, part
        elif part.kind == "field" and self.clicked(part, 0):
            part.whole, part.cursor = True, len(part.text)
            self.damage_part(part)
        elif part.kind == "field":
            part.whole = False
            row = max(0, min(part.scroll + (y - 4) // 16, len(part.lines) - 1))
            column = max(0, min(part.scroll_x + (x - 2) // 8, len(part.lines[row])))
            part.cursor = sum(len(line) + 1 for line in part.lines[:row]) + column
            part.show_cursor()
            self.damage_part(part)
        elif part.kind == "list":
            if y < part.head():
                for i, (left, width, _) in enumerate(part.columns(part.area[2] - part.area[0])):
                    if left <= x < left + width and not right:
                        w.tell(f"head {i} {inner_name(part)}")
                return
            row = part.scroll + (y - 2 - part.head()) // ROW
            if not 0 <= row < len(part.lines):
                if part.get("multiple") == "yes" and not mods:
                    part.write(selected="")
                    self.rearrange(w)
                    w.tell(f"select -1 {inner_name(part)}")
                return
            if right:
                if row not in part.selected():
                    self.select(w, part, row)
                return
            if self.clicked(part, row) and not mods:
                w.tell(f"open {row} {inner_name(part)}")
            else:
                self.select(w, part, row, mods)

    def select(self, w, part, row, mods=0):
        """Chooses an item; with Shift those from the last one on, with Ctrl one more."""
        chosen = {row}
        if part.get("multiple") == "yes":
            if mods & planpi.SHIFT:
                chosen = set(range(min(part.anchor, row), max(part.anchor, row) + 1))
            elif mods & planpi.CTRL:
                chosen = part.selected() ^ {row}
        if not mods & planpi.SHIFT:
            part.anchor = row
        part.at = row
        part.write(selected=" ".join(str(n) for n in sorted(chosen)))
        self.rearrange(w)
        w.tell(f"select {row} {inner_name(part)}")

    def move(self, x, y):
        if self.placing:
            (x0, y0), self.placing[3] = self.placing[3], (x, y)
            return self.place_by(x - x0, y - y0)
        if self.launcher:
            at = self.launcher.item_at(x, y)
            if at is not None and at != self.launcher.at:
                self.launcher.at = at
                self.damage(*self.launcher.area())
            return
        if self.menus:
            under = self.menu_under(x, y)
            if under and under[0].at != under[1] and (under[1] >= 0 or under[0] is self.menus[-1]):
                self.mark_menu(*under)
            elif not under and not isinstance(self.menus[-1].items[self.menus[-1].at][1], list) and self.menus[-1].at >= 0:
                self.mark_menu(self.menus[-1], -1)
        if not self.grab:
            return
        what, w = self.grab[:2]
        if what == "lift":                      # the right button on an edge: moves the window, or opens the menu
            x0, y0 = self.grab[2:4]
            if abs(x - x0) + abs(y - y0) > 4 and not w.maximized:
                self.grab = "move", w, x0 - w.x, y0 - w.y
                return self.move(x, y)
        elif what == "sweep":
            self.damage(*self.swept())
            self.grab = self.grab[:4] + (x, y)
            self.damage(*self.swept())
        elif what == "side":
            self.move_side(w, x, y)
        elif what == "move" and RIO:
            x0, y0, x1, y1 = w.outer()
            left, top = max(40 - w.width, min(x - self.grab[2], WIDTH - 40)), max(BAR, min(y - self.grab[3], HEIGHT - GRIP))
            self.show_outline((left, top, left + x1 - x0, top + y1 - y0))
        elif what == "move":
            self.damage_window(w)
            w.x = max(40 - w.width, min(x - self.grab[2], WIDTH - 40))
            w.y = max(BAR, min(y - self.grab[3], HEIGHT - GRIP))
            self.damage_window(w)
        elif what == "resize":
            self.damage_window(w)
            w.width, w.height = max(60, min(x + self.grab[2], 2000)), max(20, min(y + self.grab[3], 2000))
            w.lines = []
            w.layout(0, 0, w.width, w.height)
            self.damage_window(w)
        elif what == "picture":
            part = self.grab[2]
            w.tell(f"drag {x - w.x - EDGE - part.area[0]} {y - w.y - w.top - part.area[1]} {inner_name(part)}")
        elif what == "mark":
            part, x0, y0 = self.grab[2:]
            x, y = x - w.x - EDGE - part.area[0], y - w.y - w.top - part.area[1]
            high = part.area[3] - part.area[1]
            if part.scrolls() and not 0 <= y < high:
                self.scroll_page(w, part, part.scroll + (y if y < 0 else y - high))
            y += part.offset()
            if part.origin >= 0 and (part.marked or abs(x - x0) + abs(y - y0) > 4):
                self.mark(part, part.origin, part.drawing().at(x, y))
        elif what == "terminal":
            part, x0, y0 = self.grab[2:]
            x, y = x - w.x - EDGE - part.area[0], y - w.y - w.top - part.area[1]
            high = part.area[3] - part.area[1]
            if not 0 <= y < high:
                part.terminal_scroll(-1 - -y // CELL_H if y < 0 else 1 + (y - high) // CELL_H)
                self.damage_part(part)
            if part.band[0] < part.band[1] or abs(x - x0) + abs(y - y0) > 4:
                self.terminal_mark(part, part.origin, part.terminal_at(x, y))
        elif what == "button":
            part = self.grab[2]
            over = w.child_at(x - w.x - EDGE, y - w.y - w.top) is part
            if over != part.pressed:
                part.pressed = over
                self.damage_part(part)

    def release(self, x, y):
        if not self.grab:
            return
        self.move(x, y)
        what, w = self.grab[:2]
        if what in ("lift", "sweep", "side"):
            return self.rio_release(x, y)
        part = self.grab[2] if len(self.grab) in (3, 5) else None
        at, self.grab = self.grab[3:], None
        if what == "move":
            if RIO:
                self.damage_window(w)
                w.x, w.y = self.outline[:2]
                self.show_outline(None)
                self.damage_window(w)
            w.write(x=w.x, y=w.y)
        elif what == "terminal":
            pass
        elif what == "resize":
            if w.name == "Terminal":            # whole characters
                self.damage_window(w)
                w.width, w.height = max(w.width // CELL_W, 20) * CELL_W, max(w.height // CELL_H, 4) * CELL_H
            w.write(width=w.width, height=w.height)
            if w.name == "Terminal":
                self.rearrange(w)
                self.damage_window(w)
            w.tell(f"resize {w.width} {w.height}")
        elif what == "picture":
            w.tell(f"release {x - w.x - EDGE - part.area[0]} {y - w.y - w.top - part.area[1]} {inner_name(part)}")
        elif what == "mark":
            if not part.marked:
                w.tell(f"press {at[0]} {at[1]} {inner_name(part)}")
                w.tell(f"release {at[0]} {at[1]} {inner_name(part)}")
        elif part.pressed:
            part.pressed = False
            self.damage_part(part)
            w.tell("click " + inner_name(part))

    def wheel(self, x, y, turn):
        for w in reversed(self.windows):
            if w.holds(x, y):
                part = w.child_at(x - w.x - EDGE, y - w.y - w.top)
                while part and part.parent.scrolls() and not (part.kind == "field" and part.multiline()):
                    if part.scrolls() and 0 < part.scroll + turn and part.scroll + turn <= part.long() - (part.area[3] - part.area[1]):
                        break                       # one inside of it, until that is at its end
                    part = part.parent
                if part and part.kind == "terminal":
                    if screen.console_place()[4]:           # a program such as less or edit
                        for _ in range(3):
                            screen.type(planpi.UP if turn < 0 else planpi.DOWN)
                    else:
                        part.terminal_scroll(turn * 3)
                        self.damage_part(part)
                elif part and part.scrolls():
                    self.scroll_page(w, part, part.scroll + turn * (3 if part.kind == "page" else 60))
                elif part and (part.kind == "list" or part.kind == "field" and part.multiline()):
                    part.scroll = max(0, min(part.scroll + turn * 3, len(part.lines) - 1))
                    self.damage_part(part)
                elif part and part.kind in ("page", "drawing"):
                    w.tell(f"wheel {turn} {inner_name(part)}")
                return

    def power_off(self):
        """Closes everything first, as programs may want to save something; see look_ending."""
        self.ending = time.ticks_add(time.ticks_ms(), 3000), [w.path for w in self.hosts.values()]
        for w in self.running():
            w.tell("close")

    def running(self):
        """The windows of programs."""
        return [w for w in self.windows if w.pid() and w.pid() != os.getpid() and planpi.running(w.pid())]

    def look_ending(self):
        until, hosts = self.ending
        left = self.running()
        for w in left:
            if w.path in hosts:                 # a terminal, whose place another program had
                hosts.remove(w.path)
                w.tell("close")
        if left and time.ticks_diff(until, time.ticks_ms()) > 0:
            return
        self.ending = None
        if left:                                # most likely it asks something
            for w in left:
                self.focus(w)
            self.show_menu([("Power off without saving", screen.poweroff), ("Stay", lambda: None)], WIDTH // 2 - 108, BAR + 8)
        else:
            screen.poweroff()

    def close(self, w):
        """Asks the window's program; the second time, stops it if it hasn't even looked."""
        pid = w.pid()
        if pid and planpi.running(pid) and pid != os.getpid():
            if not w.closing or not os.path.exists(w.path + "/events"):
                w.closing = True
                w.tell("close")
                return
            if not w.machine() or not any(t[0] == pid and t[1] == "linkd.py" for t in planpi.tasks()):    # it has other windows, too
                planpi.kill(pid)
        delete(w.path)

    # ---- rio: no bar and no titles; a menu for the windows, which are drawn, and pulled at their edges ----
    HINTS = {"New": "Draw the new window with the right button: press, pull, let go",
             "Move": "Take the window that you want to move, with the right button",
             "Resize": "Press on a window with the right button, and then draw its new place",
             "Delete": "Press on the window to close, with the right button",
             "Hide": "Press on the window to hide, with the right button; the menu brings it back"}

    def say(self, text, seconds=None):
        """Shows a line at the bottom, for a while."""
        self.damage(*self.hint_area())
        self.hint = text
        self.hint_until = time.ticks_add(time.ticks_ms(), int(seconds * 1000)) if seconds else None
        self.damage(*self.hint_area())

    def hint_area(self):
        w = len(self.hint) * 8 + 24 if self.hint else 0
        return (WIDTH - w) // 2, HEIGHT - 32, (WIDTH + w) // 2, HEIGHT - 8

    def swept(self):
        """The area that is being drawn: the edge of the window that it will be."""
        x0, y0, x1, y1 = self.grab[2:]
        return max(min(x0, x1), 0), max(min(y0, y1), 0), min(max(x0, x1), WIDTH - 1) + 1, min(max(y0, y1), HEIGHT - 1) + 1

    def show_outline(self, area):
        """As in Plan 9, only a red edge follows the mouse; the window comes when the button is up. None: no longer."""
        thick = max(EDGE, 3)
        for a in self.outline, area:
            if a:
                x0, y0, x1, y1 = a
                for strip in (x0, y0, x1, y0 + thick), (x0, y1 - thick, x1, y1), (x0, y0 + thick, x0 + thick, y1 - thick), (x1 - thick, y0 + thick, x1, y1 - thick):
                    self.damage(*strip)
        self.outline = area

    def draw_rio(self):
        area = self.outline
        if self.grab and self.grab[0] == "sweep":
            area = x0, y0, x1, y1 = self.swept()
            screen.fill(x0, y0, x1 - x0, y1 - y0, 0xEEEEEE)     # hides what is under it
        if area:
            x0, y0, x1, y1 = area
            for i in range(min(max(EDGE, 3), (x1 - x0 + 1) // 2, (y1 - y0 + 1) // 2)):
                frame(x0 + i, y0 + i, x1 - x0 - 2 * i, y1 - y0 - 2 * i, 0xDD0000)
        if self.hint:
            x0, y0, x1, y1 = self.hint_area()
            screen.fill(x0, y0, x1 - x0, y1 - y0, 0x2A3340)
            screen.text(x0 + 12, y0 + 4, self.hint, 0xFFFFFF)

    def rio_menu(self, w, x, y):
        """w: the window whose edge was clicked, or None."""
        items = [("New", lambda: self.rio_mode("New"))]
        items += [(what, lambda what=what: self.rio_mode(what, w)) for what in ("Resize", "Move", "Delete", "Hide")]
        for hidden in sorted((h for h in self.windows if h.minimized and h.desktop == HERE), key=lambda h: h.title())[:20]:
            items.append((fit(hidden.title(), 30), lambda hidden=hidden: hidden in self.windows and self.focus(hidden)))
        names = planpi.layouts()
        items += [("Programs", self.programs("/apps")), ("More", [
            (self.clock, self.open_calendar),
            (f"Desktop {HERE}", [(self.about(n), lambda n=n: self.go(n)) for n in range(1, DESKTOPS + 1)]),
            ("Keyboard: " + planpi.layout(), lambda: planpi.layout(names[(names.index(planpi.layout()) + 1) % len(names)])),
            ("General settings", lambda: start("/apps/Settings/general_settings.py")),
            ("Terminal", self.open_terminal),
            ("Change to the desktop", lambda: settings.change("environment", "desktop")),
            ("Text screen (F12)", leave)]), ("Power off", self.power_off)]
        self.show_menu(items, x, y)

    def about(self, n):
        """A line of the menu for a desktop: its number, and what is there."""
        return fit(f"{n:2}  " + ", ".join(sorted(w.title() for w in self.windows if w.desktop == n)), 40)

    def rio_mode(self, what, w=None):
        """After a choice in the menu: does it, or waits for the mouse."""
        self.last = what
        if w not in self.windows:
            w = None
        if w and what in ("Delete", "Hide"):
            self.close(w) if what == "Delete" else self.minimize(w)
        elif w and what == "Resize" and not w.resizable():
            self.say("This window can't have another size", 3)
        else:
            self.mode = what, w
            self.say("Draw its new place with the right button: press, pull, let go" if w and what == "Resize" else self.HINTS[what])

    def end_mode(self):
        if self.grab and self.grab[0] == "sweep":
            self.damage(*self.swept())
            self.grab = None
        self.mode = None
        self.say("")

    def rio_other(self, button):
        """A press of a button. As in Plan 9, only the right one does what was chosen in the menu, and another one ends
        it; so does another one while a window is moved or pulled, which stays where it was. False: neither of these."""
        if not RIO or self.menus:
            return False
        if self.grab and self.grab[0] in ("move", "side", "lift"):
            self.grab = None
            self.show_outline(None)
        elif self.mode and (self.grab or button != 1):
            self.end_mode()
        else:
            return False
        return True

    def rio_act(self, x, y):
        """A press while something from the menu waits for it."""
        what, w = self.mode
        if w not in self.windows:
            w = None
        if what != "New" and not w:
            w = next((w for w in reversed(self.windows) if w.holds(x, y)), None)
            if not w or what == "Resize":       # beside all windows: never mind
                self.end_mode()
                if w:
                    self.focus(w)
                    self.rio_mode(what, w)
                return
        self.end_mode()
        if what in ("New", "Resize"):
            self.mode = what, w
            self.grab = "sweep", w, x, y, x, y
        elif what == "Move":
            self.focus(w)
            self.maximize(w, False)
            self.grab = "move", w, x - w.x, y - w.y
        else:
            self.rio_mode(what, w)

    def rio_edge(self, w, x, y, side, right):
        if right:
            self.grab = "lift", w, x, y
        elif w.maximized:
            pass
        elif w.resizable():
            self.grab = "side", w, side, x, y, (w.x, w.y, w.width, w.height)
        else:
            self.grab = "move", w, x - w.x, y - w.y

    def move_side(self, w, x, y):
        (across, down), x0, y0, (wx, wy, width, height) = self.grab[2:]
        wide = max(60, min(width + across * (x - x0), 2000))
        high = max(20, min(height + down * (y - y0), 2000))
        if across < 0:                          # the other edge stays where it is
            wx += width - wide
        if down < 0:
            wy += height - high
        self.show_outline((wx, wy, wx + wide + 2 * EDGE, wy + w.top + high + EDGE))

    def rio_release(self, x, y):
        what, w = self.grab[:2]
        if what == "lift":
            self.grab = None
            self.rio_menu(w, x, y)
        elif what == "side":
            moved = self.grab[3:5] != (x, y)
            x0, y0, x1, y1 = self.outline
            self.show_outline(None)
            self.grab = None
            if moved:
                self.put(w, x0, y0, x1 - x0 - 2 * EDGE, y1 - y0 - w.top - EDGE)
        else:
            x0, y0, x1, y1 = self.swept()
            what = self.mode[0]
            self.end_mode()
            if x1 - x0 < 12 and y1 - y0 < 12:   # only a click
                if what != "New":
                    return
                width, height = 656, 392        # as term9 is by itself
                x0, y0 = max(0, min(x0, WIDTH - width - 2 * EDGE)), max(0, min(y0, HEIGHT - height - 2 * EDGE))
            else:
                width, height = max(x1 - x0 - 2 * EDGE, 100), max(y1 - y0 - (w.top if w else TITLE) - EDGE, 40)
            if w:
                self.put(w, x0, y0, width, height)
            else:
                try:
                    self.wanted[planpi.spawn("/apps/term9.py")] = x0, y0, width, height
                except OSError as e:
                    self.say(f"There can't be a new window: {e}", 3)

    def put(self, w, x, y, width, height):
        """Gives a window a place and a size."""
        self.damage_window(w)
        if w.name == "Terminal":                # whole characters
            width, height = max(width // CELL_W, 20) * CELL_W, max(height // CELL_H, 4) * CELL_H
        w.write(x=x, y=y, width=width, height=height, maximized=None, inside=None)
        self.rearrange(w)
        self.damage_window(w)
        w.tell(f"resize {w.width} {w.height}")

    # ---- the keyboard ----
    def key(self, k):
        self.show_overview(False)
        if self.mode and k == 27:
            return self.end_mode()
        if self.placing and not k & planpi.SUPER:
            return self.place_key(k)
        if self.launcher and not k & (planpi.SUPER | planpi.ALT):
            return self.launcher_key(k)
        if k == planpi.ALT | (planpi.F1 + 3):     # Alt+F4
            if self.active():
                self.close(self.active())
            return
        if k & planpi.SUPER:
            shift, k = k & planpi.SHIFT, k & ~(planpi.SUPER | planpi.SHIFT)
            arrow = k in (planpi.LEFT, planpi.RIGHT, planpi.UP, planpi.DOWN)
            if self.placing:
                if arrow:
                    self.place_key(k | shift)
                if arrow or k in (ord("r"), ord("m")):  # still held down
                    return
                self.end_place(True)
            if self.launcher:
                if k == ord("d") and not shift:
                    return
                self.close_launcher()
                if k == 0:
                    return
            if self.switch:
                self.end_switch()
            if self.menus:
                self.close_menu()
            elif k == 0:                        # Super alone
                self.open_menu()
            w = self.active()
            if ord("0") <= k <= ord("9"):
                n = (k - ord("0")) or 10
                if not shift:
                    self.go(n)
                    self.show_overview()        # also if it is this one: then it only says so
                elif w:
                    self.send(w, n)
            elif k == ord("d"):
                self.show_desktop() if shift else self.open_launcher()
            elif arrow:
                self.go_beside(k)
            elif k == 10:
                start("/apps/term9.py")
            elif k == ord("r"):
                self.place("Resize")
            elif k == ord("m"):
                self.place("Move")
            elif k == ord("f") and w:
                self.maximize(w)
            elif k == ord("h") and w:
                self.minimize(w)
            return
        if self.switch and not k & planpi.ALT:
            self.end_switch()
            if k == 27:
                return
        if k & planpi.ALT:
            if self.menus:
                self.close_menu()
            self.switch_key(k)
            return
        if k == planpi.MENU:
            return self.close_menu() if self.menus else self.menu_by_key()
        if self.menus:
            self.menu_key(k)
            return
        w = self.active()
        if not w:
            return
        part = w.focus
        if k & planpi.CTRL and k & 0xFFFF in (104, 105, 106, 109) and not (part and part.kind == "drawing"):
            k &= 31                             # Backspace, Tab and Enter, as these always were
        if part and part.kind == "terminal":
            self.terminal_key(part, k)
            return
        if k in (3 | planpi.SHIFT, 22 | planpi.SHIFT) and not (part and part.kind == "page" and part.get("keys") == "all"):
            k &= 31
        if part and part.copies() and (k == 1 or k == 3 and part.marked):     # Ctrl+A, Ctrl+C
            if k == 1:
                self.mark(part, 0, len(part.text.encode()))
            else:
                self.copy(part.marked[2])
        elif part and part.kind in ("page", "drawing"):
            if not (part.scrolls() and self.page_key(w, part, k)):
                w.tell(f"key {k}")
        elif k in (9, 9 | planpi.SHIFT) and part:
            parts = [p for p in w.all() if p.kind in FOCUSABLE]
            self.focus_part(w, parts[(parts.index(part) + (1 if k == 9 else -1)) % len(parts)])
        elif part and part.kind == "field":
            self.edit(w, part, k)
        elif not (part and part.kind == "list" and self.list_key(w, part, k)):
            w.tell(f"key {k}")

    def list_key(self, w, part, k):
        """Whether the key means something in a list."""
        last = len(part.lines) - 1
        selected = part.selected()
        at = part.at if part.at in selected else min(selected, default=-1)
        if k == 10:
            if 0 <= at <= last:
                w.tell(f"open {at} {inner_name(part)}")
            return True
        base = k & ~planpi.SHIFT
        steps = {planpi.UP: at - 1, planpi.DOWN: at + 1, planpi.PAGE_UP: at - part.rows(), planpi.PAGE_DOWN: at + part.rows(),
                 planpi.HOME: 0, planpi.END: last}
        if base in steps:
            row = steps[base]
        elif printable(k) and k != 32:          # the next item that begins with this letter
            icons, letter = part.get("icons") == "yes", chr(k).lower()
            starts = [line.split("\t")[icons:][:1] for line in part.lines]
            order = list(range(at + 1, last + 1)) + list(range(0, at + 1))
            row = next((i for i in order if starts[i] and starts[i][0][:1].lower() == letter), None)
            if row is None:
                return True
        else:
            return False
        if last >= 0:
            row = max(0, min(row, last))
            part.show_row(row)
            self.select(w, part, row, k & planpi.SHIFT if k >= planpi.SPECIAL else 0)
        return True

    def edit(self, w, part, k):
        text, at = part.text, part.cursor or 0
        whole, part.whole = part.whole, False
        if whole and k in (3, 24) and part.get("secret") != "yes":      # Ctrl+C, Ctrl+X
            planpi.replace("/clipboard", None, text)
        if whole and (k in (8, 24, 127, 22, planpi.DELETE) or printable(k)):
            part.write("")                      # what is typed takes its place
            text, at, part.cursor = "", 0, 0
            part.lines = [""]
            if k in (8, 24, 127, planpi.DELETE):
                self.rearrange(w)
                w.tell("change " + inner_name(part))
        if whole and k in (3, 24):
            part.whole = k == 3
            self.damage_part(part)
            return
        row, column = part.cursor_place()
        start = at - column
        new = text
        if k in (10, 13):
            if not part.multiline():
                w.tell("enter " + inner_name(part))
                return
            new = text[:at] + "\n" + text[at:]
            at += 1
        elif k in (8, 127):
            if at:
                new = text[:at - 1] + text[at:]
                at -= 1
        elif k == planpi.DELETE:
            new = text[:at] + text[at + 1:]
        elif k == planpi.LEFT:
            at = max(at - 1, 0)
        elif k == planpi.RIGHT:
            at = min(at + 1, len(text))
        elif k == planpi.HOME:
            at = start
        elif k == planpi.END:
            at = start + len(part.lines[row])
        elif k in (planpi.UP, planpi.DOWN):
            to = row + (1 if k == planpi.DOWN else -1)
            if 0 <= to < len(part.lines):
                at = sum(len(line) + 1 for line in part.lines[:to]) + min(column, len(part.lines[to]))
        elif printable(k):
            new = text[:at] + chr(k) + text[at:]
            at += 1
        elif k == 1:                            # Ctrl+A
            part.whole, at = True, len(text)
        elif k == 22:                           # Ctrl+V: here, so that the program needn't see what is copied
            try:
                with open("/clipboard") as f:
                    copied = f.read(65536).rstrip("\n")
            except (OSError, UnicodeError):
                copied = ""
            if not part.multiline():
                copied = copied.replace("\n", " ")
            new = text[:at] + copied + text[at:]
            at += len(copied)
        else:
            w.tell(f"key {k}")
            return
        part.cursor = at
        if new != text:
            part.write(new)
            part.cursor = min(at, len(part.text))
            self.rearrange(w)
            w.tell("change " + inner_name(part))
        part.show_cursor()
        self.damage_part(part)

    # ---- everything together ----
    def run(self):
        checked = 0
        while True:
            seen = planpi.changes(ROOT)
            self.update()
            self.look_desktop()
            self.read_settings()
            self.show_clock()
            self.look_question()
            if time.ticks_diff(time.ticks_ms(), checked) > 500:
                checked = time.ticks_ms()
                self.remove_dead()
                self.saving = {path: pid for path, pid in self.saving.items() if planpi.running(pid)}
                self.wanted = {pid: place for pid, place in self.wanted.items() if planpi.running(pid)}
            if self.copying:
                self.take_copied()
            if self.hint_until is not None and time.ticks_diff(time.ticks_ms(), self.hint_until) >= 0:
                self.say("")
            if self.overview is not None and time.ticks_diff(time.ticks_ms(), self.overview) >= 0:
                self.show_overview(False)
            if self.ending:
                self.look_ending()
            self.redraw()
            events, new_text = screen.wait(seen, 1 if self.overview is None else 0.2)
            if new_text and not events:
                time.sleep(0.02)                # a program that prints a lot: show it in steps
            if new_text:
                for w in self.windows:
                    for p in w.all():
                        if p.kind == "terminal":
                            self.damage_part(p)
            for kind, x, y, value in events:
                self.mouse = x, y
                if self.question:                   # nothing else gets anything
                    if kind == screen.KEY and not value & (planpi.ALT | planpi.SUPER):
                        yes = self.question.key(value)
                        self.damage(*self.question.area())
                        if yes is not None:
                            self.reply(yes)
                    elif kind == screen.PRESS and value & 255 == 0:
                        self.press_question(x, y)
                    elif kind == screen.LAYOUT:
                        self.damage_bar()
                elif kind == screen.KEY:
                    self.key(value)
                elif kind == screen.MOVE:
                    self.move(x, y)
                elif kind == screen.WHEEL:
                    self.wheel(x, y, value)
                elif kind == screen.LAYOUT:
                    self.damage_bar()
                    if RIO and not self.mode and planpi.layout() != self.layout:
                        self.say("Keyboard: " + planpi.layout(), 2)
                    self.layout = planpi.layout()
                elif kind == screen.PRESS and self.rio_other(value & 255):
                    pass
                elif kind == screen.PRESS and value & 255 == 2:
                    self.plumb(x, y, True)
                elif kind == screen.PRESS and value & 255 == 0 and value & planpi.CTRL and self.plumb(x, y, False):
                    pass
                elif kind == screen.PRESS and value & 255 < 2:
                    if not self.grab:
                        self.button = value & 255
                    self.press(x, y, value & ~255, value & 255 == 1)
                    self.held = (x, y, time.ticks_ms()) if self.menus and not self.grab else None
                elif kind == screen.RELEASE and value & 255 == self.button:
                    self.let_go(x, y) if self.held else self.release(x, y)
            self.point()


def whole(top):
    """The inside of a window that fills the screen. top: the height of its title."""
    return WIDTH - 2 * EDGE, HEIGHT - BAR - top - EDGE


def enter(environment):
    """Returns whether it is another one than before."""
    global RIO, BAR, TITLE, EDGE
    before, RIO = RIO, environment == "rio"
    BAR, TITLE, EDGE = (0, 4, 4) if RIO else (26, 24, 1)
    return RIO != before


def inner_name(part):
    return part.path[len(part.window.path) + 1:]


def delete(path):
    import shutil
    shutil.rmtree(path, ignore_errors=True)


def start(path, *args):
    try:
        planpi.spawn(path, *args)
    except OSError as e:
        print(f"desktop: cannot start {path}: {e}")


def make_terminal():
    folder = ROOT + "/Terminal"
    os.makedirs(folder + "/console", exist_ok=True)
    change(folder, x=340, y=330, width=CONSOLE_W, height=CONSOLE_H)
    change(folder + "/console", kind="terminal", x=0, y=0, width=0, height=0)


def leave():
    screen.close()
    sys.exit()


if "--help" in sys.argv:
    sys.exit(print(__doc__))
if sys.argv[1:] != ["--show"]:
    if sys.argv[1:] in (["rio"], ["desktop"]):
        try:
            if settings.load().get("environment", "desktop") != sys.argv[1]:
                settings.change("environment", sys.argv[1])     # if it is shown already, it changes now
        except OSError as e:
            print(f"desktop: {settings.FILE}: {e}")
    elif sys.argv[1:]:
        sys.exit("Usage: desktop [rio | desktop]")
    planpi.spawn(__file__, "--show")             # in the background, so that the shell goes on
    sys.exit()
try:
    screen.open()
except OSError as e:
    sys.exit(f"desktop: {e}")
os.makedirs(ROOT, exist_ok=True)
if not os.path.exists(notice.SEEN) and not os.path.exists(ROOT + "/A test system"):
    start("/bin/testsystem.py")
Desktop().run()
