"""A window to choose a file in, for opening and for saving.

    path = choose("Attach a file", "Attach", "/home")                       # None if it was closed
    path = choose("Open", kinds=("Pictures", (".png", ".jpg")))             # shows only these, until one wants all files
    path = choose("Save as", "Save", "/home/documents", save="a.txt")       # a file that needn't exist

With save, it has asked already whether a file that is there may be replaced.
"""
import os
import time

import planpi
from window import Window, dialog

PLACES = ("Home", "/home"), ("Documents", "/home/documents"), ("Pictures", "/home/pictures"), ("Downloads", "/home/downloads")
_last = []                                      # the folder of what was chosen last, in this program


def size_of(size):
    return f"{size} B" if size < 1000 else f"{size / 1024:.0f} KB" if size < 1000 << 10 else f"{size / (1 << 20):.1f} MB"


def inside(folder, endings=()):
    """[(name, whether it is a folder, size, time)], folders first."""
    out = []
    for name in os.listdir(folder):
        if name[0] == ".":
            continue
        path = os.path.join(folder, name)
        try:
            is_folder = os.path.isdir(path)
            if is_folder or not endings or name.lower().endswith(endings):
                about = os.stat(path)
                out.append((name, is_folder, 0 if is_folder else about.st_size, about.st_mtime))
        except OSError:
            pass                                # gone meanwhile
    return sorted(out, key=lambda f: (not f[1], f[0].lower()))


def free_name(folder, name):
    """The name, or with a number if there is such a file already: "a 2.txt"."""
    stem, dot, end = name.rpartition(".")
    if not stem:
        stem, dot, end = name, "", ""
    for n in range(1, 1000):
        new = stem + (f" {n}" if n > 1 else "") + dot + end
        if not os.path.exists(os.path.join(folder, new)):
            break
    return new


def places():
    """[(name, path)] of what is at the left."""
    out = [p for p in PLACES if os.path.isdir(p[1])]
    try:
        out += [(name + " (far)", "/far/" + name) for name in sorted(os.listdir("/far")) if name[0] != "."]
    except OSError:
        pass
    return out + [("Everything", "/")]


class Chooser:
    def __init__(self, title, button, folder, save, kinds, ending):
        self.save, self.kinds, self.ending = save, kinds, ending
        self.filtered = bool(kinds)
        self.there, self.sort_by, self.backwards = [], 0, False
        self.at = None                          # the number of the selected line
        self.seen = 0
        w = self.w = Window(title, width=620, height=420, place="center")
        w.add("button", "up", "Up", x=8, y=8, width=48, height=26)
        w.add("field", "folder", "", x=64, y=8, width=-120, height=26)
        w.add("button", "new", "New folder", x=-112, y=8, width=104, height=26)
        self.places = places()
        w.add("list", "places", "\n".join("folder\t" + name.replace("\t", " ") for name, _ in self.places), x=8, y=42, width=136, height=-114, icons="yes")
        w.add("list", "files", x=152, y=42, width=-8, height=-114, icons="yes", columns="0 -88 -148", header="Name|Size|Changed")
        w.add("text", "label", "Save as:" if save is not None else "File:", x=8, y=-99, width=136, height=16, align="right")
        w.add("field", "path", save or "", x=152, y=-104, width=-8, height=26)
        w.add("text", "wrong", "", x=152, y=-70, width=-8, height=16, color="red")
        if kinds:
            w.add("button", "kinds", kinds[0], x=8, y=-40, width=180, height=28, drop=f"{kinds[0]}|All files")
        w.add("button", "ok", button, x=-208, y=-40, width=96, height=28)
        w.add("button", "cancel", "Cancel", x=-104, y=-40, width=96, height=28)
        self.folder = None
        for start in [folder] + _last + ["/home/documents", "/home", "/"]:
            if start and os.path.isdir(start) and self.go(os.path.abspath(start)):
                break
        if save is None:
            w.set(focus="files")
        else:
            w["path"].set(select=1)             # what is typed takes its place
            w.set(focus="path")

    def wrong(self, text):
        self.w["wrong"].text = text

    def go(self, to, select=None):
        """Shows a folder; returns whether that was possible. select: a name in it."""
        try:
            found = inside(to, self.kinds[1] if self.filtered else ())
        except OSError as e:
            self.wrong(f"{to}: {e.strerror or e}")
            return False
        keys = (lambda f: f[0].lower()), (lambda f: f[2]), (lambda f: f[3])
        found.sort(key=keys[self.sort_by], reverse=self.backwards)
        found.sort(key=lambda f: not f[1])
        if to != self.folder:
            self.folder = to
            self.w["folder"].text = to
            here = next((i for i, (_, path) in enumerate(self.places) if path == to), "")
            self.w["places"].set(selected=here)
        self.seen = planpi.changes(to)
        self.there = ([] if to == "/" else [("..", True, 0, None)]) + found
        self.at = next((i for i, f in enumerate(self.there) if f[0] == select), None)
        lines = ["\t".join(("up" if name == ".." else "folder" if is_folder else "file", name.replace("\n", " ").replace("\t", " "), "" if is_folder else size_of(size),
                            "" if when is None else time.strftime("%d.%m.%Y %H:%M", time.localtime(when)))) for name, is_folder, size, when in self.there]
        self.w["files"].set(selected="" if self.at is None else self.at)
        self.w["files"].text = "\n".join(lines)
        self.wrong("")
        return True

    def again(self):
        """The same folder, as it is now."""
        self.go(self.folder, self.there[self.at][0] if self.at is not None else None)

    def up(self):
        if self.folder != "/":
            self.go(os.path.dirname(self.folder), os.path.basename(self.folder))

    def new_folder(self):
        name = dialog("New folder", f"Name of the new folder in {self.folder}:", ("Create", "Cancel"), "")
        name = (name or "").strip()
        if not name:
            return
        if "/" in name or name in (".", ".."):
            return self.wrong("A name can't have a / in it")
        try:
            os.mkdir(os.path.join(self.folder, name))
        except OSError as e:
            return self.wrong(f"{name}: " + {17: "this name exists already", 13: "not allowed in this folder"}.get(e.errno, str(e.strerror or e)))
        self.go(os.path.join(self.folder, name))

    def take(self, name):
        """Goes into a folder, or returns the path of a file."""
        path = os.path.normpath(os.path.join(self.folder, name))
        if name == "..":
            return self.up()
        if os.path.isdir(path):
            if self.go(path) and self.save is None:
                self.w["path"].text = ""
            return None
        if self.save is None:
            if os.path.isfile(path):
                return path
            return self.wrong(f"There is no such file: {os.path.basename(path)}")
        if name.endswith("/") or not os.path.isdir(os.path.dirname(path)):
            return self.wrong(f"There is no folder {path if name.endswith('/') else os.path.dirname(path)}")
        if self.ending and "." not in os.path.basename(path):
            path += self.ending
        if os.path.isdir(path):
            return self.wrong(f"{os.path.basename(path)} is a folder")
        if os.path.exists(path) and dialog("Save as", f"{path} exists already.\nReplace it?", ("Replace", "Cancel")) != "Replace":
            return None
        return path

    def event(self, e):
        """The path, if one was chosen."""
        row = e.values[0] if e.values else -1
        if e.name == "files" and e.kind in ("select", "open"):
            if not 0 <= row < len(self.there):
                self.at = None
                return None
            self.at = row
            name, is_folder = self.there[row][:2]
            if e.kind == "open":
                return self.take(name)
            if not is_folder or self.save is None:
                self.w["path"].text = "" if is_folder else name
            self.wrong("")
        elif e.name == "places" and e.kind in ("select", "open") and 0 <= row < len(self.places):
            self.go(self.places[row][1])
        elif e.kind == "head":
            self.backwards = self.sort_by == row and not self.backwards
            self.sort_by = row
            self.again()
        elif e.kind == "menu" and e.name == "kinds":
            self.filtered = row == 0
            self.w["kinds"].text = self.kinds[0] if self.filtered else "All files"
            self.again()
        elif e.kind == "click" and e.name == "up" or e.kind == "key" and e.values[0] == 8:
            self.up()
        elif e.kind == "click" and e.name == "new":
            self.new_folder()
        elif e.kind == "enter" and e.name == "folder":
            to = os.path.normpath(os.path.join(self.folder, self.w["folder"].text.strip()))
            if os.path.isdir(to):
                self.go(to)
            else:
                self.wrong(f"There is no folder {to}")
        elif e.kind == "enter" or e.kind == "click" and e.name == "ok":
            name = self.w["path"].text.strip()
            if name:
                return self.take(name)
            if self.at is not None:
                return self.take(self.there[self.at][0])
            self.wrong("Which name?" if self.save is not None else "Which file?")
        elif e.kind == "tick" and planpi.changes(self.folder) != self.seen:
            self.again()                        # somebody else changed something
        return None


def choose(title, button="Open", folder=None, save=None, kinds=None, ending=""):
    """folder: where to begin; None: where the last file was, or in /home/documents. save: the name to begin with, for saving.
    kinds: (what they are called, their endings). ending: for a name that is saved without one."""
    c = Chooser(title, button, folder, save, kinds, ending)
    try:
        for e in c.w.events(every=1):
            if e.kind == "click" and e.name == "cancel" or e.kind == "key" and e.values[0] == 27:
                return None
            path = c.event(e)
            if path:
                _last[:] = [os.path.dirname(path)]
                return path
    finally:
        c.w.close()
