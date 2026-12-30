"""Pictures to choose from: small ones from /home/pictures and /home/downloads.

    path = choose("Insert a picture")       # in a window of its own; None if it was closed
"""
import os

import _image
from window import Window, dialog
import choosing

FOLDERS = "/home/pictures", "/home/downloads"
KINDS = ".png", ".jpg", ".jpeg", ".gif"
SMALL, ACROSS = (160, 100), 4                       # size of a small picture, and how many in a row
WIDTH = ACROSS * 172 + 20                           # of a window with a Gallery


def found():
    out = []
    for folder in FOLDERS:
        try:
            out += [f"{folder}/{n}" for n in sorted(os.listdir(folder)) if n.lower().endswith(KINDS) and n[0] != "."]
        except OSError:
            pass
    return out


def small(path):
    """The picture in a small size, as a PPM file, or None if it can't be shown."""
    try:
        if os.stat(path).st_size > 8 << 20:
            return None
        with open(path, "rb") as f:
            data = f.read()
        width, height, _ = _image.size(data)
        share = min(SMALL[0] / width, SMALL[1] / height)
        return _image.ppm(data, max(1, round(width * share)), max(1, round(height * share)), 0xFFFFFF)
    except (OSError, ValueError, TypeError, MemoryError):
        return None


class Gallery:
    """Two rows of small pictures in a window, at y. paths: {part: file} of those that are shown."""

    def __init__(self, window, y):
        self.w, self.y, self.page, self.paths, self.found = window, y, 0, {}, found()
        window.add("text", "gallery title", "Pictures from /home/pictures and /home/downloads", x=16, y=y, color="blue")
        if len(self.found) > 2 * ACROSS:
            window.add("button", "more", "More", x=-76, y=y - 4, width=64)
        self.show()

    def show(self):
        for name in self.paths:
            self.w[name].remove()
        self.paths = {}
        for path in self.found[self.page * 2 * ACROSS:][:2 * ACROSS]:
            picture = small(path)
            if picture is None:
                continue
            at = len(self.paths)
            name = f"picture {at}"
            frame = self.w.add("box", name, x=12 + at % ACROSS * 172, y=self.y + 22 + at // ACROSS * 134, width=SMALL[0] + 8, height=SMALL[1] + 28)
            width, height = (int(n) for n in picture[:20].split()[1:3])
            part = frame.add("box", "use", x=4 + (SMALL[0] - width) // 2, y=4 + (SMALL[1] - height) // 2, width=width, height=height)
            with open(part.folder + "/picture.ppm", "wb") as f:
                f.write(picture)
            part.set(kind="picture")
            frame.add("text", "name", os.path.basename(path).rpartition(".")[0][:20], x=4, y=SMALL[1] + 8, width=SMALL[0], height=16, align="center")
            self.paths[name] = path

    def event(self, event):
        """The path of a picture that was clicked, or None."""
        if event.kind == "click" and event.name == "more":
            self.page = self.page + 1 if (self.page + 1) * 2 * ACROSS < len(self.found) else 0
            self.show()
        elif event.kind == "press":
            return self.paths.get(event.name.partition("/")[0])


def ask(title, button):
    """Asks for the path of any other picture."""
    path = choosing.choose(title, button, "/home/pictures", kinds=("Pictures", KINDS))
    if path is None:
        return None
    if small(path) is None:
        dialog(title, f"{path} is not a picture that can be shown.")
        return None
    return path


def choose(title, button="Insert"):
    w = Window(title, width=WIDTH, height=344, resizable="no", place="center")
    try:
        w.add("button", "other", "Another picture...", x=16, y=-36)
        gallery = Gallery(w, 12)
        for event in w.events():
            path = ask(title, button) if event.kind == "click" and event.name == "other" else gallery.event(event)
            if path:
                return path
    finally:
        w.close()
