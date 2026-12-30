"""Draws with the mouse. Save, or Ctrl+S, makes a PNG picture of it."""
import os

import planpi
import png
from choosing import choose
from saving import explain, store
from window import Window, dialog

WIDTH, HEIGHT = 400, 310
KINDS = "Pictures", (".png",)
COLORS = {"black": (0, 0, 0), "red": (200, 60, 60), "orange": (224, 128, 48), "yellow": (232, 200, 64),
          "green": (46, 158, 80), "blue": (47, 111, 208), "purple": (138, 80, 192), "white": (255, 255, 255)}

w = Window("Paint", width=WIDTH + 60, height=HEIGHT + 16, resizable="no")
for i, name in enumerate(COLORS):
    w.add("button", name, " ", x=8, y=8 + i * 30, width=36, height=26, background=name)
w.add("button", "clear", "New", x=6, y=-64, width=40)
w.add("button", "save", "Save", x=6, y=-34, width=40)
picture = w.add("picture", "picture", x=52, y=8).folder + "/picture.ppm"
header = b"P6\n%d %d\n255\n" % (WIDTH, HEIGHT)


def clear():
    with open(picture, "wb") as f:
        f.write(header + b"\xff" * (WIDTH * HEIGHT * 3))


def line(f, x0, y0, x1, y1):
    """Rows of the brush along the way, each written in its place in the file."""
    rows = {}
    steps = max(abs(x1 - x0), abs(y1 - y0), 1)
    for i in range(0, steps + 1, 2) if steps > 2 else range(steps + 1):
        x, y = x0 + (x1 - x0) * i // steps, y0 + (y1 - y0) * i // steps
        for dy, half in (-2, 1), (-1, 2), (0, 2), (1, 2), (2, 1):
            left, right = rows.get(y + dy, (WIDTH, -1))
            rows[y + dy] = min(left, x - half), max(right, x + half)
    for y, (left, right) in rows.items():
        left, right = max(left, 0), min(right, WIDTH - 1)
        if 0 <= y < HEIGHT and left <= right:
            f.seek(len(header) + (y * WIDTH + left) * 3)
            f.write(bytes(color) * (right - left + 1))


def save():
    """Returns whether the picture is in a file now."""
    global path, changed
    while True:
        chosen = choose("Save as", "Save", os.path.dirname(path) if path else "/home/pictures", os.path.basename(path or "drawing.png"), KINDS, ".png")
        if not chosen:
            return False
        if not chosen.lower().endswith(".png"):
            dialog("Paint", "Paint makes PNG pictures: the name has to end with .png")
            continue
        try:
            with open(picture, "rb") as f:
                f.seek(len(header))
                data = png.encode(WIDTH, HEIGHT, f.read())
            store(chosen, data)
        except OSError as e:
            dialog("Paint", explain(chosen, e))
            continue
        path, changed = chosen, False
        w.set(title=f"Paint: {os.path.basename(path)}")
        return True


def may_leave():
    """Whether the picture can go: it is saved, or not wanted."""
    if not changed:
        return True
    answer = dialog("Paint", f"Save the changes to {os.path.basename(path) if path else 'the new picture'}?", ("Save", "Don't save", "Cancel"))
    return answer == "Don't save" or answer == "Save" and save()


def event(e):
    """Returns whether it was the last one."""
    global color, last, path, changed
    if e.kind == "close":
        return may_leave()
    if e.kind == "click":
        if e.name == "clear":
            if may_leave():
                clear()
                path, changed = None, False
                w.set(title="Paint")
        elif e.name == "save":
            save()
        else:
            color = COLORS[e.name]
    elif e.kind == "key" and e.values[0] == 19:             # Ctrl+S
        save()
    elif e.kind in ("press", "drag", "release"):
        x, y = e.values
        if e.kind == "press":
            last = x, y
        if last:
            with open(picture, "r+b") as f:
                line(f, *last, x, y)
            changed = True
        last = (x, y) if e.kind != "release" else None


clear()
color, last = COLORS["black"], None
path, changed = None, False                     # the file that it was saved in; whether there is more now
while True:
    seen = planpi.changes(w.folder)
    if not seen:
        break                                   # somebody deleted the window
    events = w.poll()
    if any([event(e) for e in events]):
        w.close()
        break
    if not events:
        planpi.wait_change(w.folder, seen)
