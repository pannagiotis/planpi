"""pictures.py <file>: shows a picture (PNG, JPEG, GIF, WebP or PPM), as large as the window. Arrows: the others in its folder."""
import os
import shutil
import sys

import _image
import planpi
import settings
from choosing import choose
from window import Window

KINDS = ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ppm"
BAR = 36


def beside(path, step):
    """The next picture in the same folder, or the one before."""
    folder, name = os.path.split(path)
    names = sorted(n for n in os.listdir(folder) if n.lower().endswith(KINDS) and n[0] != "." or n == name)
    return os.path.join(folder, names[(names.index(name) + step) % len(names)])


def show(path):
    """Puts it into the window; returns whether that was possible."""
    w["picture"].remove()
    w.set(title=os.path.basename(path), file=path)
    room = w.size()[0] - 16, w.size()[1] - BAR - 8
    if path.lower().endswith(".ppm"):
        far = (planpi.real("/windows") or "").startswith("/far/")    # another machine can't read files here
        part = w.add("picture", "picture", x=8, y=BAR, file=None if far else planpi.real(path))
        if far:
            shutil.copyfile(path, part.folder + "/picture.ppm")
        return
    try:
        with open(path, "rb") as f:
            data = f.read()
        width, height, _ = _image.size(data)
        share = min(1, room[0] / width, room[1] / height)
        size = max(1, int(width * share)), max(1, int(height * share))
        picture = _image.ppm(data, *size, 0xFFFFFF)
    except (OSError, ValueError, TypeError, MemoryError):
        w.add("text", "picture", "This picture can't be shown: it is damaged, too large, or of another kind.", x=16, y=BAR + 16, width=-16)
        return
    part = w.add("box", "picture", x=8 + (room[0] - size[0]) // 2, y=BAR + (room[1] - size[1]) // 2, width=size[0], height=size[1])
    with open(part.folder + "/picture.ppm", "wb") as f:
        f.write(picture)
    part.set(kind="picture")
    w["size"].text = f"{width} x {height}" + (f", shown at {round(share * 100)}%" if share < 1 else "")


path = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else None
if path is None or not os.path.isfile(path):
    path = choose("Open a picture", folder="/home/pictures", kinds=("Pictures", KINDS))
    if not path:
        sys.exit()
w = Window(os.path.basename(path), width=680, height=500, background="#E4E7EB")
w.add("button", "back", "\u2190", x=8, y=5, width=32)
w.add("button", "next", "\u2192", x=44, y=5, width=32)
w.add("button", "paper", "Use as background", x=148, y=5)
w.add("button", "open", "Open", x=84, y=5, width=56)
w.add("text", "size", x=314, y=10, width=-8, height=16, color="grey")
w.add("box", "picture")
show(path)
for event in w.events():
    k = event.values[0] if event.kind == "key" else None
    if event.name == "paper":
        settings.change("wallpaper", path)
    elif event.name == "open" or k == 15:
        other = choose("Open a picture", folder=os.path.dirname(path), kinds=("Pictures", KINDS))
        if other:
            path = other
            show(path)
    elif event.name in ("back", "next") or k in (planpi.LEFT, planpi.RIGHT, planpi.PAGE_UP, planpi.PAGE_DOWN, 32):
        path = beside(path, -1 if event.name == "back" or k in (planpi.LEFT, planpi.PAGE_UP) else 1)
        show(path)
    elif event.kind == "resize":
        show(path)
