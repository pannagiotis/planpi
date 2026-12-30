"""calendar.py [day | right top]: a calendar with notes. Each day that has some is a text file, such as
/home/calendar/2026-12-26, and so is a day here. right, top: where on the screen the window's upper right corner goes."""
import os
import sys

import planpi
from datetime import date, timedelta
from window import Window

if "--help" in sys.argv:
    sys.exit(print(__doc__))
FOLDER = "/home/calendar"
WIDTH, HEIGHT = 330, 400
CELL_W, CELL_H = 45, 28
ONE = timedelta(days=1)


def months_from(day, n):
    """The same day n months later, or the last one of that month."""
    month = day.year * 12 + day.month - 1 + n
    year, month = month // 12, month % 12 + 1
    if not 1 <= year <= 9998:
        return day
    last = (date(year + month // 12, month % 12 + 1, 1) - ONE).day
    return date(year, month, min(day.day, last))


def day_of(text):
    """The date in a text such as 2026-12-26, or today."""
    try:
        return date.fromisoformat(text)
    except ValueError:
        return date.today()


def notes(day):
    try:
        with open(f"{FOLDER}/{day.isoformat()}") as f:
            return f.read()
    except (OSError, UnicodeError):
        return ""


class Calendar:
    def __init__(self):
        place = {}
        if len(sys.argv) == 3 and sys.argv[1].isdigit() and sys.argv[2].isdigit():
            place = {"x": int(sys.argv[1]) - WIDTH - 12, "y": int(sys.argv[2])}
        self.today = date.today()
        self.day = day_of(sys.argv[1]) if len(sys.argv) == 2 else self.today
        self.shown = {}                         # what each button looks like now
        self.w = w = Window("Calendar", width=WIDTH, height=HEIGHT, resizable="no", focus="notes", **place)
        w.add("button", "back", "<", x=8, y=8, width=32)
        w.add("text", "month", x=44, y=13, width=162, align="center")
        w.add("button", "next", ">", x=210, y=8, width=32)
        w.add("button", "today", "Today", x=250, y=8, width=72)
        for i, name in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")):
            w.add("text", name, name, x=8 + i * CELL_W, y=44, width=CELL_W - 3, align="center", color="red" if i > 4 else "grey")
        for i in range(42):
            w.add("button", f"day{i}", x=8 + i % 7 * CELL_W, y=64 + i // 7 * CELL_H, width=CELL_W - 3, height=CELL_H - 3)
        w.add("text", "about", x=8, y=242, width=WIDTH - 16)
        w.add("field", "notes", x=8, y=264, width=WIDTH - 16, height=HEIGHT - 272)
        self.go(self.day)

    def show(self):
        """The month with the chosen day, and the days around it in the same weeks."""
        first = self.day.replace(day=1)
        self.start = first - timedelta(days=first.weekday())
        try:
            busy = set(os.listdir(FOLDER))
        except OSError:
            busy = ()
        self.seen = planpi.changes(FOLDER)
        self.w["month"].text = self.day.strftime("%B %Y")
        for i in range(42):
            day = self.start + timedelta(days=i)
            noted = day.isoformat() in busy
            face, ink = "#FFE9A8" if noted else "white", "red" if i % 7 > 4 else "black"
            if day.month != self.day.month:
                face, ink = "#F5EBCB" if noted else "#E9ECF0", "grey"
            if day == self.today:
                face, ink = "#BFE3C6", ink
            if day == self.day:
                face, ink = "blue", "white"
            look = f"{day.day}*" if noted else str(day.day), face, ink
            if self.shown.get(i) != look:
                self.shown[i] = look
                part = self.w[f"day{i}"]
                part.text = look[0]
                part.set(background=face, color=ink)

    def go(self, day):
        self.day = day
        self.w["about"].text = "Notes for " + day.strftime("%A ") + str(day.day) + day.strftime(" %B %Y") + ":"
        self.w["notes"].text = notes(day)
        self.show()

    def keep(self):
        """Notes are kept while they are typed; a day without any has no file."""
        text, file = self.w["notes"].text, f"{FOLDER}/{self.day.isoformat()}"
        try:
            if text.strip():
                os.makedirs(FOLDER, exist_ok=True)
                planpi.replace(file, None, text)
            elif os.path.exists(file):
                os.remove(file)
        except OSError as e:
            self.w["about"].text = f"The notes can't be saved: {e.strerror or e}"
        self.show()

    def run(self):
        for event in self.w.events(every=10):
            if event.kind == "click":
                if event.name in ("back", "next"):
                    self.go(months_from(self.day, 1 if event.name == "next" else -1))
                elif event.name == "today":
                    self.go(date.today())
                elif event.name[3:].isdigit():
                    self.go(self.start + timedelta(days=int(event.name[3:])))
            elif event.kind == "again":             # the user has pointed at a day somewhere
                self.go(day_of(event.name))
            elif event.kind == "change":
                self.keep()
            elif event.kind == "key":
                key = event.values[0]
                if key in (planpi.PAGE_UP, planpi.PAGE_DOWN):
                    self.go(months_from(self.day, 1 if key == planpi.PAGE_DOWN else -1))
                elif key == 27:
                    return self.w.close()
            elif event.kind == "tick":
                if self.today != date.today():
                    self.today = date.today()
                    self.show()
                if planpi.changes(FOLDER) != self.seen:  # another program has changed a note
                    if self.w["notes"].text != notes(self.day):
                        self.w["notes"].text = notes(self.day)
                    self.show()


Calendar().run()
