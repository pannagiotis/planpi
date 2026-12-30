"""Windows made of folders and files.

    from window import Window

    w = Window("Hello", width=200, height=90)
    w.add("text", "label", "What is your name?")
    w.add("field", "name")
    w.add("button", "ok", "OK")
    for event in w.events():
        if event.kind == "click":
            w["label"].text = "Hello " + w["name"].text

A window is a folder in /windows and each part of it a folder inside. This module
only writes the files there; /bin/desktop.py shows them. WINDOWS.md describes them.
"""
import os
import re

import planpi

ROOT = "/windows"
_numbers = {"select": 1, "open": 1, "menu": 1, "head": 1, "key": 1, "press": 2, "act": 2, "drag": 2, "release": 2, "resize": 2, "wheel": 1, "scroll": 1, "picture": 3}
_property = re.compile(r"([a-z_]+):(?: (.*)|)$")


def parse(contents):
    """Splits a contents file into its properties and the text below them."""
    properties = {}
    start = 0
    while start < len(contents):
        end = contents.find("\n", start)
        if end < 0:
            end = len(contents)
        line = contents[start:end]
        if not line:
            start = end + 1
            break
        match = _property.match(line)
        if not match:
            break
        properties[match.group(1)] = (match.group(2) or "").strip()
        start = end + 1
    return properties, contents[start:]


def build(properties, text):
    head = "".join(f"{k}: {str(v).replace(chr(10), ' ')}\n" for k, v in properties.items() if v is not None)
    return head + "\n" + text


def read(folder):
    try:
        with open(folder + "/contents") as f:
            return f.read()
    except OSError:
        return None


def change(folder, text=None, **properties):
    """Changes some properties, or the text, and leaves the others as they are now."""
    while True:
        old = read(folder)
        now, body = parse(old or "")
        now.update(properties)
        new = build(now, body if text is None else text)
        if new == old or planpi.replace(folder + "/contents", old, new):
            return


class Event:
    """kind: click, change, enter, select, open, menu, head, press, act, picture, drag, release, wheel, scroll, key, resize, again, close or tick.
    name: the part it happened to; with again, what the program would have been started with, see WINDOWS.md. values: numbers, such as the position in a picture."""

    def __init__(self, line):
        self.kind, _, rest = line.partition(" ")
        words = rest.split(" ", _numbers.get(self.kind, 0))
        numbers = _numbers.get(self.kind, 0)
        self.values = [int(n) for n in words[:numbers]]
        self.name = " ".join(words[numbers:])

    def __repr__(self):
        return f"Event({self.kind!r}, name={self.name!r}, values={self.values})"


class Part:
    def __init__(self, folder):
        self.folder = folder

    def add(self, kind, name, text="", **properties):
        """Adds a part inside this one: text, button, field, list, picture, page, box or terminal."""
        folder = f"{self.folder}/{name}"
        os.mkdir(folder)
        change(folder, str(text), kind=kind, **properties)
        return Part(folder)

    def __getitem__(self, name):
        folder = f"{self.folder}/{name}"
        if not os.path.isdir(folder):
            raise KeyError(name)
        return Part(folder)

    @property
    def text(self):
        return parse(read(self.folder) or "")[1]

    @text.setter
    def text(self, value):
        change(self.folder, str(value))

    def get(self, name, default=None):
        return parse(read(self.folder) or "")[0].get(name, default)

    def set(self, **properties):
        """Changes properties; None removes one."""
        change(self.folder, **properties)

    def remove(self):
        import shutil
        for _ in range(20):                 # the desktop may write into the folder while it is being deleted
            shutil.rmtree(self.folder, ignore_errors=True)
            if not os.path.exists(self.folder):
                break


class Window(Part):
    def __init__(self, title, text="", name=None, **properties):
        if not os.path.isdir(ROOT):
            real = planpi.real(ROOT) or ""
            if real.startswith("/far/"):    # on another machine: /bin/linkd.py makes it while there is a connection
                raise ConnectionError("there is no connection to " + real.split("/")[2])
            os.makedirs(ROOT, exist_ok=True)
        name = (name or title).replace("/", "-").lstrip(".")[:40] or "window"
        number = 1
        while True:
            super().__init__(f"{ROOT}/{name}" + (f" {number}" if number > 1 else ""))
            try:
                os.mkdir(self.folder)
                break
            except FileExistsError:
                number += 1
        change(self.folder, text, title=title, pid=os.getpid(), space=planpi.space(), **properties)

    def size(self):
        """(width, height) of the inside."""
        now = parse(read(self.folder) or "")[0]
        if now.get("maximized") == "yes" and "inside" in now:
            return tuple(int(n) for n in now["inside"].split())
        return tuple(int(now.get(n) or 0) for n in ("width", "height"))

    def poll(self):
        """The events since the last time, without waiting."""
        taken = planpi.take(self.folder + "/events")
        return [Event(line) for line in (taken or "").split("\n") if line]

    def events(self, every=None):
        """Waits for events and yields them until the window is closed. With every, there
        is also a "tick" after that many seconds without another event."""
        while True:
            seen = planpi.changes(self.folder)
            if not seen:
                return                      # somebody deleted the folder
            events = self.poll()
            for event in events:
                if event.kind == "close":
                    self.remove()
                    return
                yield event
            if not events and planpi.wait_change(self.folder, seen, every) == seen:
                yield Event("tick")

    close = Part.remove


def dialog(title, text, buttons=("OK",), field=None, secret=False):
    """Asks something in a window of its own and waits. Returns the name of the button,
    or with field (the text to start with) what was typed; None if it was closed.
    secret: what is typed isn't shown."""
    lines = text.split("\n")
    width = min(max([len(line) * 8 + 32 for line in lines] + [320 if field is not None else 200]
                    + [sum(max(len(name) * 8 + 24, 72) + 8 for name in buttons) + 24]), 640)
    w = Window(title, width=width, resizable="no", place="center")
    try:
        w.add("text", "a text", text, x=16, y=16, width=-16)
        rows = sum(max(1, -(-len(line) * 8 // (width - 32))) for line in lines)
        y = 16 + rows * 16 + 12
        if field is not None:
            w.add("field", "field", field, x=16, y=y, width=-16, secret="yes" if secret else None)
            w.set(focus="field")
            y += 38
        x = width - 8
        for name in reversed(buttons):
            x -= max(len(name) * 8 + 24, 72) + 8
            w.add("button", name, x=x, y=y, width=max(len(name) * 8 + 24, 72), height=28)
        w.set(height=y + 40)
        for event in w.events():
            if event.kind == "click":
                return event.name if field is None else w["field"].text if event.name == buttons[0] else None
            if event.kind == "enter":
                return w["field"].text
            if event.kind == "key" and event.values[0] == 10 and field is None:
                return buttons[0]
            if event.kind == "key" and event.values[0] == 27:
                return None
    finally:
        w.close()
