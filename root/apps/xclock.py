"""xclock: the clock of the X Window System.

    xclock.py               hands, as it was the last time
    xclock.py -digital      the date and time as text; -analog: hands
    xclock.py -update 1     looks each second and has a hand for the seconds; from 30 on, there is none

The window can have any size. The right button changes both; that is kept in /home/settings/xclock."""
import math
import sys
import time

import _image
import fonts
import planpi
import settings
from window import Window

KEPT = "/home/settings/xclock"
SIZES = {False: (164, 164), True: (280, 40)}    # digital: width, height, as long as nobody changes them
LETTERS = 170                                   # tenths of a pixel


def draw(width, height, hour, minute, second=None):
    """The clock as a PPM picture."""
    cx, cy = width / 2, height / 2
    r = max(min(width, height) / 2 - 6, 4)

    def at(turn, far, aside=0):                 # turn: part of the way around, from the top; aside: to the right of that
        a = turn * 2 * math.pi
        return "%.1f %.1f" % (cx + r * (far * math.sin(a) + aside * math.cos(a)), cy - r * (far * math.cos(a) - aside * math.sin(a)))

    def hand(turn, long, wide):
        return f"M{at(turn, long)} L{at(turn, -wide, wide)} L{at(turn, -wide, -wide)} Z "

    ticks = "".join(f"M{at(i / 60, 0.95 if i % 5 else 0.88)} L{at(i / 60, 1)} " for i in range(60))
    hands = hand((hour % 12 + minute / 60) / 12, 0.45, 0.06) + hand((minute + (second or 0) / 60) / 60, 0.75, 0.06)
    more = ""
    if second is not None:                      # a line, and a small diamond on it
        t = second / 60
        more = f'<path d="M{at(t, 0)} L{at(t, 0.85)}" stroke="#000" stroke-width="1"/><path d="M{at(t, 0.85)} L{at(t, 0.72, 0.035)} L{at(t, 0.59)} L{at(t, 0.72, -0.035)} Z" fill="#000"/>'
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
<path d="{ticks}" stroke="#000" stroke-width="{max(1, r / 80):.1f}" fill="none"/><path d="{hands}" fill="#000"/>{more}</svg>'''
    return _image.ppm(svg.encode(), width, height, 0xFFFFFF)


class Clock:
    def __init__(self, digital, seconds):
        self.digital, self.seconds = digital, seconds
        width, height = SIZES[digital]
        self.w = Window("xclock", width=width, height=height, background="white")
        self.face = self.w.add("box", "face", x=0, y=0, width=0, height=0)
        self.kind()

    def kind(self):
        self.shown = None
        menu = f"{'Hands' if self.digital else 'Digital'}|{'Without seconds' if self.seconds else 'Seconds'}"
        if self.digital:
            self.face.set(kind="drawing", background="white", menu=menu)
        else:
            self.show()                         # a picture needs its file first
            self.face.set(kind="picture", background="white", menu=menu)
            self.face.text = ""

    def show(self):
        now = time.localtime()
        size = width, height = self.w.size()
        new = tuple(now)[:6 if self.seconds else 5], size
        if new == self.shown or width < 1 or height < 1:
            return
        self.shown = new
        if self.digital:
            text = time.strftime("%a %d %b %Y  %H:%M" + (":%S" if self.seconds else ""), now)
            # the widest figures, so that nothing moves each second
            wide = fonts.get("sans").widths("".join("0" if c.isdigit() else c for c in text), LETTERS)[-1]
            self.face.text = f"text {max(4, int(width - wide) // 2)} {height // 2 + LETTERS // 30} {LETTERS} sans #000000 {text}"
        else:
            picture = draw(width, height, now[3], now[4], now[5] if self.seconds else None)
            planpi.replace(self.face.folder + "/picture.ppm", None, picture)

    def choose(self, line):
        if line == 0:
            usual = self.w.size() == SIZES[self.digital]
            self.digital = not self.digital
            if usual and self.w.get("maximized") != "yes":
                self.w.set(width=SIZES[self.digital][0], height=SIZES[self.digital][1])
        else:
            self.seconds = not self.seconds
        self.kind()
        planpi.replace(KEPT, None, f"digital: {'yes' if self.digital else 'no'}\nseconds: {'yes' if self.seconds else 'no'}\n")

    def run(self):
        while True:
            seen = planpi.changes(self.w.folder)
            if not seen:
                return
            for e in self.w.poll():
                if e.kind == "close":
                    return self.w.close()
                if e.kind == "menu":
                    self.choose(e.values[0])
            hidden = self.w.get("minimized") == "yes"
            if not hidden:
                self.show()
            now = time.time()
            planpi.wait_change(self.w.folder, seen, None if hidden else (1 if self.seconds else 60) - now % (1 if self.seconds else 60) + 0.01)


def main():
    kept = settings.load(KEPT)
    digital, seconds = kept.get("digital") == "yes", kept.get("seconds") == "yes"
    words = sys.argv[1:]
    while words:
        word = words.pop(0)
        if word in ("-digital", "-analog"):
            digital = word == "-digital"
        elif word == "-update" and words and words[0].isdigit():
            seconds = int(words.pop(0)) < 30
        else:
            return print("usage: xclock.py [-digital | -analog] [-update SECONDS]")
    Clock(digital, seconds).run()


if __name__ == "__main__":
    try:
        main()
    except (FileNotFoundError, KeyError):       # the window was removed
        pass
