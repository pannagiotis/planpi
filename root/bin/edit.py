"""edit <file>: a text editor in the style of pico, with highlighting for Python, HTML, CSS, JavaScript and PHP."""
import os
import sys

import planpi
from planpi import BLACK, BLUE, GREY, DARK_GREY, YELLOW, WHITE
from editing import Text, ctrl, language, visible

if "--help" in sys.argv:
    sys.exit(print(__doc__))
CANCEL = (3, 27, 17)            # Ctrl-C, Escape, Ctrl-Q


def put(text):
    print(text, end="")


def fit(text, n):
    """Exactly n characters: cut, or filled with spaces."""
    return text[:n] + " " * (n - len(text))


class Cancelled(Exception):
    pass


class Editor(Text):
    def __init__(self, name):
        super().__init__()
        self.fit()
        self.top = self.left = 0                # first visible line and column
        self.running = True
        self.set_file(name)
        if name and os.path.exists(name):
            with open(name) as f:
                self.lines = f.read().split("\n")
        else:
            self.message = "New file"

    def fit(self):
        """The size of the terminal can change."""
        self.width, self.height = planpi.size()
        self.rows = max(self.height - 4, 1)     # lines of text on the screen

    # ---- drawing ----
    def draw_line(self, row, y):
        planpi.move(0, row)
        used = 0
        if y < len(self.lines):
            line = self.lines[y]
            sel_from = sel_to = -1
            if sel := self.selection():
                (y1, x1), (y2, x2) = sel
                if y1 <= y <= y2:
                    sel_from = x1 if y == y1 else 0
                    sel_to = x2 if y == y2 else len(line) + 1   # shows the line end as selected too
            colors = self.line_colors(y)
            i, stop = self.left, min(len(line), self.left + self.width)
            while i < stop:
                start = i
                shade, selected = colors[i], sel_from <= i < sel_to
                if not visible(line[i]):        # one cell for a tab or special character
                    planpi.color(*((WHITE, BLUE) if selected else (DARK_GREY, BLACK)))
                    put(">" if line[i] == "\t" else "?")
                    i += 1
                    continue
                while i < stop and colors[i] == shade and (sel_from <= i < sel_to) == selected and visible(line[i]):
                    i += 1
                planpi.color(*((WHITE, BLUE) if selected else (shade, BLACK)))
                put(line[start:i])
            used = max(0, stop - self.left)
            if used < self.width and self.left <= len(line) and sel_from <= len(line) < sel_to:
                planpi.color(WHITE, BLUE)
                put(" ")
                used += 1
        planpi.color(GREY, BLACK)
        put(" " * (self.width - used))

    def draw_message(self, text):
        planpi.move(0, self.height - 3)
        planpi.color(YELLOW, BLACK)
        put(fit(text, self.width))

    def draw_help(self, row, items):
        planpi.move(0, row)
        items = items[:self.width // 13]
        for item in items:
            key, label = item.split(" ", 1)
            planpi.color(BLACK, GREY)
            put(key)
            planpi.color(GREY, BLACK)
            put(fit(" " + label, 13 - len(key)))
        put(" " * (self.width - 13 * len(items)))

    def draw(self):
        self.fit()
        self.top = max(min(self.top, self.y), self.y - self.rows + 1)
        if self.x < self.left:
            self.left = max(0, self.x - 10)
        elif self.x >= self.left + self.width:
            self.left = self.x - self.width + 10
        planpi.move(0, 0)
        planpi.color(BLACK, GREY)
        place = f"line {self.y + 1}/{len(self.lines)} col {self.x + 1}"
        put(fit("  edit   " + (self.file or "New file"), max(self.width - 36, 0)) + fit("Modified" if self.changed else "", 10)
            + fit(place, min(26, max(self.width - 10, 0))))
        for row in range(self.rows):
            self.draw_line(row + 1, self.top + row)
        self.draw_message(self.message)
        self.draw_help(self.height - 2, ("^S Save", "^O Save as", "^F Find", "^Z Undo", "^C Copy", "^V Paste"))
        self.draw_help(self.height - 1, ("^Q Quit", "^G Go to", "^A All", "^Y Redo", "^X Cut", "^K Cut line"))

    def pasting(self):
        return planpi.key_ready()

    # ---- questions on the message line ----
    def ask(self, label, answer=""):
        while True:
            room = self.width - len(label) - 1
            shown = label + answer[-room:]
            self.draw_message(shown)
            planpi.move(len(shown), self.height - 3)
            k = planpi.key()
            if k == 10:
                return answer
            if k in CANCEL:
                raise Cancelled
            if k == 8:
                answer = answer[:-1]
            elif k == planpi.RESIZED:
                self.draw()
            elif 32 <= k < planpi.SPECIAL and len(answer) < 200:
                answer += chr(k)

    def confirm(self, question):
        question += " (y/n, ^C to cancel) "
        self.draw_message(question)
        planpi.move(len(question), self.height - 3)
        while True:
            k = planpi.key()
            if k in b"yY":
                return True
            if k in b"nN":
                return False
            if k == planpi.RESIZED:
                self.draw()
                self.draw_message(question)
            if k in CANCEL:
                raise Cancelled

    # ---- files ----
    def set_file(self, name):
        self.file = name
        self.highlighting = language(name)

    def save(self, new_name=False):
        name = self.file
        if new_name or not name:
            name = self.ask("File name: ", name)
            if not name:
                raise Cancelled
            if name != self.file and os.path.exists(name) and not self.confirm(f"Replace the existing {name}?"):
                raise Cancelled
        try:
            with open(name, "w") as f:
                f.write("\n".join(self.lines))
        except PermissionError:
            self.message = f"{name} may not be changed there; see far -w" if planpi.is_far(name) else f"Only the administrator may change {name}: sudo edit, or save it in /home"
            return False
        except OSError as e:
            self.message = f"Cannot write {name}: {e.strerror or e}"
            return False
        self.set_file(name)
        self.changed = False
        self.message = f"Saved {len(self.lines)} lines to {name}"
        return True

    def quit(self):
        if self.changed and self.confirm("Save the changes?") and not self.save():
            return
        self.running = False

    # ---- finding ----
    def find(self):
        what = self.ask(f"Find [{self.last_search}]: " if self.last_search else "Find: ") or self.last_search
        if not what:
            return
        super().find(what)

    def go_to_line(self):
        answer = self.ask("Line number: ")
        if not answer.isdigit():
            self.message = "Not a line number" if answer else ""
            return
        self.anchor = None
        self.go((max(1, min(int(answer), len(self.lines))) - 1, 0))

    commands = dict(Text.commands)
    commands.update({
        ctrl("S"): save, ctrl("O"): lambda self: self.save(True), ctrl("Q"): quit,
        ctrl("F"): find, ctrl("G"): go_to_line,
    })

    def run(self):
        while self.running:
            if not planpi.key_ready():           # fall behind on drawing, not on typing
                self.draw()
            planpi.move(self.x - self.left, self.y - self.top + 1)
            try:
                self.handle(planpi.key())
            except Cancelled:
                self.message = "Cancelled"
            except MemoryError:
                self.message = "Out of memory: that change is too large"


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if os.path.isdir(name):
        sys.exit(f"{name} is a folder")
    try:
        editor = Editor(name)
    except UnicodeError:
        sys.exit(f"{name} is not a text file")
    planpi.clear()
    editor.run()
    planpi.color()
    planpi.clear()


if __name__ == "__main__":
    main()
