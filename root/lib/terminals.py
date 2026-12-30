"""A terminal such as xterm, for programs on other computers: /bin/ssh.py uses it.

_vt.Screen, in C, understands the codes and keeps the cells. Here is what shows them, in a window of the desktop
or on the text screen, and what turns keys into the codes that those programs expect."""
import select
import sys
import time

import _vt
import planpi
from planpi import CTRL, SHIFT

CLIPBOARD = "/clipboard"
PAST = 2000                                     # rows that have gone up and can still be looked at
MARKED = 0x34557A
_letters = {planpi.UP: "A", planpi.DOWN: "B", planpi.RIGHT: "C", planpi.LEFT: "D", planpi.HOME: "H", planpi.END: "F"}
_numbers = {planpi.INSERT: 2, planpi.DELETE: 3, planpi.PAGE_UP: 5, planpi.PAGE_DOWN: 6}
_numbers.update({planpi.F1 + i: n for i, n in enumerate((0, 0, 0, 0, 15, 17, 18, 19, 20, 21, 23))})


class Closed(Exception):
    """The user has closed the window."""


def encode(k, app_cursor=False):
    """The bytes for a key as from planpi.key()."""
    mods, base = 1 + bool(k & SHIFT) + 4 * bool(k & CTRL), k & ~(SHIFT | CTRL)
    if base in _letters:
        if mods > 1:
            return f"\x1b[1;{mods}{_letters[base]}".encode()
        return (("\x1bO" if app_cursor else "\x1b[") + _letters[base]).encode()
    if planpi.F1 <= base < planpi.F1 + 4:
        letter = "PQRS"[base - planpi.F1]
        return (f"\x1b[1;{mods}{letter}" if mods > 1 else "\x1bO" + letter).encode()
    if base in _numbers:
        return (f"\x1b[{_numbers[base]};{mods}~" if mods > 1 else f"\x1b[{_numbers[base]}~").encode()
    if base == 9 and mods == 2:
        return b"\x1b[Z"
    if base == 10:
        return b"\r"
    if base == 8:
        return b"\x7f"
    if k & CTRL and 64 <= base < 128:
        base &= 31
    return chr(base).encode() if 0 < base < planpi.SPECIAL else b""


class Terminal:
    """What the window and the text screen have in common. size: a new one (columns, rows), which the other side has to
    know; it is taken away with take_size()."""

    def __init__(self, columns, rows, past):
        self.screen = _vt.Screen(columns, rows, past)
        self.typed = bytearray()                # for the other side
        self.new_size = None
        self.dirty = True
        self.drawn = time.ticks_ms()

    def feed(self, data):
        self.screen.feed(data)
        self.typed += self.screen.answer()
        self.dirty = True

    def show(self, text):
        self.feed(text.replace("\n", "\r\n").encode())

    def take(self):
        """What has been typed since the last time, as bytes."""
        typed, self.typed = bytes(self.typed), bytearray()
        return typed

    def take_size(self):
        size, self.new_size = self.new_size, None
        return size

    def ask(self, prompt, shown=True):
        """Lets the user type a line. None: Ctrl-C, Ctrl-D or Esc."""
        self.show("\r" * (self.screen.x > 0) + "\n" * (self.screen.x > 0) + prompt)
        line = ""
        self.take()
        while True:
            self.wait(None)
            text = self.take().decode("utf-8", "replace")
            if text.startswith("\x1b") and len(text) > 1:
                continue                        # an arrow and so on
            for c in text:
                if c in "\r\n":
                    self.show("\n")
                    return line
                if c in "\x03\x04\x1b":
                    self.show("\n")
                    return None
                if c == "\x7f":
                    if line and shown:
                        self.show("\b \b")
                    line = line[:-1]
                elif c == "\x15":
                    self.show("\b \b" * len(line) if shown else "")
                    line = ""
                elif c >= " ":
                    line += c
                    if shown:
                        self.show(c)

    def wait(self, sock, writing=False, or_typed=False):
        """Until the socket is ready; without one, or with or_typed, also until something is typed. Shows what is new."""
        while True:
            self.look()
            if (self.typed or self.new_size) and (or_typed or sock is None):
                self.draw_soon()
                return
            left = 1000                         # then look whether the window is still there
            if self.dirty:                      # not more often than can be seen
                since = time.ticks_diff(time.ticks_ms(), self.drawn)
                if since >= 40:
                    self.draw()
                else:
                    left = min(left, 40 - since)
            poll = select.poll()
            self.watch(poll)
            if sock is not None:
                poll.register(sock, select.POLLOUT if writing else select.POLLIN)
            ready = poll.poll(left)
            if sock is not None and any(r[0] is sock or r[0] == sock.fileno() for r in ready):
                self.draw_soon()
                return

    def draw_soon(self):
        if self.dirty and time.ticks_diff(time.ticks_ms(), self.drawn) >= 40:
            self.draw()

    def draw(self):
        self.dirty = False
        self.paint()
        self.drawn = time.ticks_ms()


class InWindow(Terminal):
    def __init__(self, name, title):
        from window import Window
        super().__init__(80, 24, PAST)
        self.w = Window(title, name=name, width=656, height=392)
        self.page = self.w.add("page", "text", x=0, y=0, width=0, height=0, background="#%06x" % _vt.PAPER, color="#%06x" % _vt.INK, keys="all", menu="Copy|Paste|Clear what has gone")
        self.w.set(focus="text")
        self.title, self.told = title, ""
        self.view = None                        # the first row shown, if that isn't the end; rows are counted from the very first
        self.mark = self.anchor = None          # what is marked: ((y, x), (y, x))
        self.clicked = 0, None
        self.events = planpi.Watch(self.w.folder + "/events")
        self.before = None

    def first(self):
        """The number of the oldest row that is kept."""
        return self.screen.gone - self.screen.past

    def set_title(self, title):
        if title != self.title:
            self.title = title
            self.w.set(title=title)

    def watch(self, poll):
        poll.register(self.events, select.POLLIN)

    def look(self):
        if not planpi.changes(self.w.folder):
            raise Closed
        events = self.w.poll()
        self.events.look()
        for e in events:
            if e.kind == "close":
                raise Closed
            self.event(e)

    def event(self, e):
        s = self.screen
        if e.kind == "key":
            self.key(e.values[0])
        elif e.kind == "resize":
            columns, rows = max(10, (e.values[0] - 16) // 8), max(3, (e.values[1] - 6) // 16)
            if (columns, rows) != (s.columns, s.rows):
                s.resize(columns, rows)
                self.new_size = s.columns, s.rows
                self.mark = self.view = None
        elif e.kind == "wheel":
            if s.other:                         # less, vim: they have no rows here to go back to
                self.typed += encode(planpi.UP if e.values[0] < 0 else planpi.DOWN, s.app_cursor) * 3
            else:
                self.scroll(e.values[0] * 3)
        elif e.kind == "press":
            place, (then, before) = self.place(*e.values), self.clicked
            self.anchor, self.mark = place, None
            now = time.ticks_ms()
            if before == place and time.ticks_diff(now, then) < 500:
                self.mark = self.word(place)
            self.clicked = now, place
        elif e.kind == "drag" and self.anchor:
            if e.values[1] < 0 or e.values[1] > 4 + 16 * s.rows:
                self.scroll(-1 if e.values[1] < 0 else 1)
            place = self.place(*e.values)
            self.mark = (min(place, self.anchor), max(place, self.anchor)) if place != self.anchor else None
        elif e.kind == "menu":
            if e.values[0] == 0:
                self.copy()
            elif e.values[0] == 1:
                self.paste()
            else:
                s.feed(b"\x1b[3J")
                self.view = self.mark = None
        self.dirty = True

    def place(self, x, y):
        s = self.screen
        row, column = (y - 4) // 16, max(0, min((x - 4 + 3) // 8, s.columns))
        top = self.first() + s.past if self.view is None else self.view
        return top + max(0, min(row, s.rows - 1)), column

    def word(self, place):
        y, x = place
        line = self.screen.text(y - self.first(), 0, y - self.first(), self.screen.columns)
        letter = lambda i: 0 <= i < len(line) and (line[i].isalnum() or line[i] in "_-./~:@")
        start = end = x
        while letter(start - 1):
            start -= 1
        while letter(end):
            end += 1
        return ((y, start), (y, end)) if end > start else None

    def scroll(self, n):
        s, first = self.screen, self.first()
        now = first + s.past if self.view is None else self.view
        now = max(first, now + n)
        self.view = now if now < first + s.past else None
        self.dirty = True

    def copy(self):
        if self.mark:
            (y1, x1), (y2, x2) = self.mark
            first = self.first()
            text = self.screen.text(y1 - first, x1, y2 - first, x2)
            with open(CLIPBOARD, "w") as f:
                f.write(text)

    def paste(self):
        try:
            with open(CLIPBOARD) as f:
                text = f.read()
        except (OSError, UnicodeError):
            return
        text = "".join(c for c in text.replace("\r\n", "\n").replace("\n", "\r") if c >= " " and c != "\x7f" or c in "\r\t")
        if self.screen.brackets:                # the program wants to know that this wasn't typed
            text = "\x1b[200~" + text + "\x1b[201~"
        self.typed += text.encode()
        self.view = None

    def key(self, k):
        s = self.screen
        if k in (3 | SHIFT, CTRL | planpi.INSERT) or k == 3 and self.mark:
            self.copy()
            if k == 3:
                self.mark = None
        elif k in (22 | SHIFT, SHIFT | planpi.INSERT):
            self.paste()
        elif k in (SHIFT | planpi.PAGE_UP, SHIFT | planpi.PAGE_DOWN) and not s.other:
            self.scroll((s.rows - 1) * (-1 if k & ~SHIFT == planpi.PAGE_UP else 1))
        else:
            self.view = self.mark = None
            self.typed += encode(k, s.app_cursor)

    def paint(self):
        s, first = self.screen, self.first()
        if self.view is not None and self.view < first:
            self.view = first                   # what was looked at is no longer kept
        top = s.past if self.view is None or s.other else self.view - first
        if self.mark:
            (y1, x1), (y2, x2) = self.mark
            text, inks, shades, styles = s.page(top, y1 - first, x1, y2 - first, x2, MARKED)
        else:
            text, inks, shades, styles = s.page(top)
        y = s.past + s.y - top
        cursor = f"{y} {s.x}" if s.visible and y < s.rows else None
        now = text, inks, shades, styles, cursor, f"{top} {s.rows} {s.past + s.rows}" if s.past else None
        if now != self.before:
            self.before = now
            from window import build
            head = {"kind": "page", "x": 0, "y": 0, "width": 0, "height": 0, "background": "#%06x" % _vt.PAPER, "color": "#%06x" % _vt.INK, "keys": "all",
                    "menu": "Copy|Paste|Clear what has gone", "inks": inks or None, "shades": shades or None, "styles": styles or None, "cursor": cursor, "scroll": now[5]}
            if not planpi.replace(self.page.folder + "/contents", None, build(head, text)):
                raise Closed

    def close(self):
        self.w.close()


class OnText(Terminal):
    """The whole text screen."""

    def __init__(self, name, title):
        columns, rows = planpi.size()
        super().__init__(columns, rows, 0)
        self.rows = []                          # as they are on the screen
        planpi.raw(True)
        planpi.clear()

    def set_title(self, title):
        pass

    def watch(self, poll):
        poll.register(sys.stdin, select.POLLIN)

    def look(self):
        while planpi.key_ready():
            k = planpi.key()
            if k == planpi.RESIZED:
                self.screen.resize(*planpi.size())
                self.new_size = self.screen.columns, self.screen.rows
                self.rows = []
                self.dirty = True
            else:
                self.typed += encode(k, self.screen.app_cursor)

    def paint(self):
        s = self.screen
        if len(self.rows) != s.rows:
            self.rows = [None] * s.rows
        for y in range(s.rows):
            row = s.row(y)
            if row == self.rows[y]:
                continue
            self.rows[y] = row
            planpi.move(0, y)
            for i, (text, ink, paper) in enumerate(row):
                if y == s.rows - 1 and i == len(row) - 1:
                    text = text[:-1]            # the last cell would scroll the screen
                planpi.color(ink, paper)
                print(text, end="")
        planpi.color()
        planpi.move(s.x, s.y)

    def close(self):
        planpi.color()
        planpi.clear()
        planpi.raw(False)


def open_terminal(name, title):
    """In a window if the desktop is there."""
    return (InWindow if planpi.graphics() else OnText)(name, title)
