"""mailpage: a mail that is a page (HTML), as the text of a "drawing". /apps/mail.py starts it, for each such mail anew.

It reads four lines: the file with the page, the width and height that there is for it, and "show", if the user wants to see its
pictures. It prints lines such as "long: 1200", an empty line, the drawing, and "end".

A mail comes from anybody, so it can do nothing here but be looked at: no scripts are run, and nothing is got from the net, no
styles and no pictures, for whoever sent it would learn from that when it was read, and where. It only says how many pictures there
are ("pictures: 3") and where ("want: https://..."). If they are wanted, /bin/mailget.py has put them into /home/mail/pictures, or
/bin/maild.py beside the page, and they are drawn into /home/mail/drawn.

And if a page or picture should find a mistake in what takes them apart: /limits/bin/mailpage.py lets this program read the mail
and /lib, and write what it has drawn, and no more; it has no network."""
import os
import sys
from urllib.parse import unquote

import _image
import _web

PICTURES, DRAWN = "/home/mail/pictures", "/home/mail/drawn"
MOST, PIXELS = 100, 3 << 20                     # pictures; pixels of all that is drawn
EVERYWHERE = 0, 1 << 26


def read(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return b""


class Pictures:
    def __init__(self, page, folder):
        self.page, self.folder = page, folder
        self.got, self.inside, self.data = {}, {}, {}

    def load(self):
        """What there is: from the net, and inside of the message."""
        for line in read(PICTURES + "/list").decode("utf-8", "replace").split("\n"):
            number, _, url = line.partition(" ")
            self.got[url] = f"{PICTURES}/{number}"
        for line in read(self.folder + "/info").decode("utf-8", "replace").split("\n"):
            name, _, value = line.partition(": ")
            words = value.split(" ", 3)
            if name.startswith("inside ") and len(words) == 4:
                self.inside[words[3]] = f"{self.folder}/inside-{name[7:]}"

    def missing(self):
        """[(number, its whole address)] of those of which nothing is known. Some are only there to tell that the message was read:
        nobody could see them, so they count as if they weren't there."""
        out, seen = [], set()
        for number, address, node, width, _ in self.page.unsized() + self.page.pictures(*EVERYWHERE):
            if number in seen:
                continue
            seen.add(number)
            address = address.strip()
            if address.startswith("//"):
                address = "https:" + address
            sides = [self.page.get(node, side) for side in ("width", "height")] if node >= 0 else []
            tiny = 0 < width <= 2 or any((s or "").strip().rstrip("px") in ("0", "1", "2") for s in sides)
            out.append((number, "" if tiny or len(address) > 4000 and address[:5] != "data:" else address))
        return out

    def find(self, address):
        low = address[:8].lower()
        if low.startswith("data:"):
            head, _, data = address.partition(",")
            if not head.lower().endswith(";base64"):
                return unquote(data).encode()
            from binascii import a2b_base64
            return a2b_base64("".join(unquote(data).split()))
        if low.startswith("cid:"):
            path = self.inside.get(unquote(address[4:]))
        else:
            path = self.got.get(address)
        return read(path) if path else b""

    def place(self, lay_out):
        """Tells the page how large they are. Returns its height."""
        high = lay_out()
        for _ in range(4):                      # with these there, others can come into sight
            missing = self.missing()
            if not missing:
                break
            for number, address in missing:
                size = None
                if address and len(self.data) < MOST:
                    try:
                        data = self.find(address)
                        size = _image.size(data) if data else None
                    except (ValueError, MemoryError):
                        pass
                if size:
                    self.data[number] = data
                self.page.picture(number, *(size[:2] if size else (0, 0)), bool(size) and size[2] == "svg shape")
            high = lay_out()
        return high

    def draw(self):
        """Makes the files that the drawing names. Returns their names."""
        done, pixels = set(), 0
        for name, number, w, h, whole_w, whole_h, x, y, back in self.page.shots(*EVERYWHERE):
            if name in done or pixels + w * h > PIXELS:
                continue
            try:
                data, *colors = self.page.svg(-number) if number < 0 else (self.data.get(number, b""),)
                picture = _image.ppm(data, whole_w, whole_h, back, (x, y, w, h), *colors)
                with open(f"{DRAWN}/{name}", "wb") as f:
                    f.write(picture)
            except (ValueError, MemoryError, OSError):
                continue                        # damaged, or no room
            done.add(name)
            pixels += w * h
        return done


def main():
    if "--help" in sys.argv:
        return print(__doc__)
    path, width, height, show = input(), int(input()), int(input()), input() == "show"
    fonts = [read(f"/lib/fonts/{name}{style}.font") for name in ("sans", "serif", "mono") for style in ("", "-bold", "-italic", "-bold-italic")]
    page = _web.Page(read(path), _web.Fonts(fonts), lambda: None, False, False)
    for _ in range(100):                        # styles from elsewhere: it does without them
        missing = page.sheets(width, height)
        if not missing:
            break
        for number, address in missing:
            page.sheet(number, None)
    pictures, head, there = Pictures(page, os.path.dirname(path)), "", set()
    if show:
        pictures.load()
        high = pictures.place(lambda: page.layout(width, height, False, False))
        there = pictures.draw()
    else:
        page.layout(width, height, False, False)
        all = [address for _, address in pictures.missing() if address[:5].lower() in ("http:", "https", "data:") or address[:4].lower() == "cid:"][:MOST]
        count = len(all) + sum(s[1] < 0 for s in page.shots(*EVERYWHERE))
        head = f"pictures: {count}\n" + "".join(f"want: {' '.join(a.split())}\n" for a in all if a[:4].lower() == "http")
        high = page.layout(width, height, False, True)
    drawing = "\n".join(line for line in page.drawing().split("\n") if not line.startswith("picture ") or line.rpartition(" ")[2] in there)
    sys.stdout.write(f"long: {high}\nbackground: #{page.background():06x}\n{head}\n{drawing}\nend\n")


if __name__ == "__main__":
    main()
