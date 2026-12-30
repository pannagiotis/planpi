"""catclock: a cat that shows the time. Its eyes and its tail go from side to side."""
import math
import time

import _image
import planpi
from window import Window, build

WIDTH, HEIGHT = 200, 400
PAPER = 0xFFFFEA
STEPS = 8                                       # pictures from one side to the other
EYES, DIAL, TAIL = (40, 48, 120, 40), (44, 146, 112, 112), (20, 286, 160, 114)      # what moves: x, y, width, height


def draw(swing, hour, minute, area=None):
    """The cat as a PPM picture. swing: -1 to 1, where the tail is."""
    look, end, bend = 9 * swing, 100 + 62 * swing, 100 + 8 * swing
    marks = "".join('<path d="M%.1f %.1f L%.1f %.1f" stroke="#202020" stroke-width="%d"/>' % (
        100 + r * math.sin(a), 202 - r * math.cos(a), 100 + 50 * math.sin(a), 202 - 50 * math.cos(a), 2 if i % 3 else 4)
        for i in range(12) for a in (i * math.pi / 6,) for r in (45 if i % 3 else 41,))
    a, b = (hour % 12 + minute / 60) * math.pi / 6, minute * math.pi / 30
    hands = "".join('<path d="M%.1f %.1f L%.1f %.1f" stroke="#202020" stroke-width="%d" stroke-linecap="round"/>' % (
        100 - 7 * math.sin(t), 202 + 7 * math.cos(t), 100 + long * math.sin(t), 202 - long * math.cos(t), thick) for t, long, thick in ((a, 26, 6), (b, 39, 3)))
    eyes = "".join(f'<ellipse cx="{x}" cy="68" rx="19" ry="15" fill="#fff"/><ellipse cx="{x + look:.1f}" cy="68" rx="5" ry="12" fill="#202020"/>' for x in (76, 124))
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="200" height="400" viewBox="0 0 200 400">
<path d="M100 270 C100 330 {bend:.1f} 340 {(100 + end) / 2:.1f} 362 S{end:.1f} 384 {end + 14 * swing:.1f} 366" fill="none" stroke="#202020" stroke-width="15" stroke-linecap="round"/>
<path d="M44 60 L42 6 L84 30 Z M156 60 L158 6 L116 30 Z" fill="#202020"/>
<path d="M52 42 L50 20 L68 31 Z M148 42 L150 20 L132 31 Z" fill="#E08A9A"/>
<ellipse cx="100" cy="72" rx="62" ry="50" fill="#202020"/>
<ellipse cx="100" cy="200" rx="70" ry="86" fill="#202020"/>
<ellipse cx="62" cy="284" rx="34" ry="14" fill="#202020"/><ellipse cx="138" cy="284" rx="34" ry="14" fill="#202020"/>
<ellipse cx="58" cy="286" rx="22" ry="8" fill="#fff"/><ellipse cx="142" cy="286" rx="22" ry="8" fill="#fff"/>
{eyes}
<ellipse cx="86" cy="98" rx="17" ry="13" fill="#fff"/><ellipse cx="114" cy="98" rx="17" ry="13" fill="#fff"/>
<ellipse cx="100" cy="89" rx="7" ry="5" fill="#E08A9A"/>
<path d="M84 104 Q92 112 100 103 Q108 112 116 104" fill="none" stroke="#202020" stroke-width="2"/>
<path d="M74 96 L30 88 M74 100 L28 102 M126 96 L170 88 M126 100 L172 102" stroke="#9A9A9A" stroke-width="1.5"/>
<path d="M100 130 L66 116 L66 144 Z M100 130 L134 116 L134 144 Z" fill="#C83C3C"/><circle cx="100" cy="130" r="7" fill="#902424"/>
<circle cx="100" cy="202" r="54" fill="#fff"/>{marks}{hands}<circle cx="100" cy="202" r="4" fill="#C83C3C"/>
</svg>'''
    return _image.ppm(svg.encode(), WIDTH, HEIGHT, PAPER, *([area] if area else []))


def main():
    w = Window("catclock", width=WIDTH, height=HEIGHT, resizable="no", background="#%06X" % PAPER)

    def part(name, area):
        return w.add("box", name, x=area[0], y=area[1], width=area[2], height=area[3])

    def keep(where, name, picture):
        with open(f"{where.folder}/{name}", "wb") as f:
            f.write(picture)

    now = time.localtime()[3:5]
    cat = part("cat", (0, 0, WIDTH, HEIGHT))
    keep(cat, "picture.ppm", draw(0, *now))
    cat.set(kind="picture")
    eyes, dial, tail = part("eyes", EYES), part("hands", DIAL), part("tail", TAIL)
    for step in range(STEPS + 1):               # these stay the same: only the hands are drawn again
        swing = math.sin((step / STEPS - 0.5) * math.pi)
        keep(eyes, f"{step}.ppm", draw(swing, *now, EYES))
        keep(tail, f"{step}.ppm", draw(swing, *now, TAIL))
    steps = [[(part.folder + "/contents", build({"kind": "picture", "x": x, "y": y, "width": width, "height": height, "file": f"{step}.ppm"}, ""))
              for part, (x, y, width, height) in ((eyes, EYES), (tail, TAIL))] for step in range(STEPS + 1)]
    shown = at = None
    while True:
        now = time.localtime()[3:5]
        if now != shown:
            shown = now
            keep(dial, "new.ppm", draw(0, *now, DIAL))
            dial.set(kind="picture", file="new.ppm")
        if any(e.kind == "close" for e in w.poll()):
            return w.close()
        if w.get("minimized") == "yes":
            time.sleep(0.5)
            continue
        beat = time.ticks_ms() // 125 % (2 * STEPS)         # a second to each side
        step = beat if beat <= STEPS else 2 * STEPS - beat
        if step != at:
            at = step
            for contents, text in steps[step]:
                planpi.replace(contents, None, text)
        time.sleep(0.125 - time.ticks_ms() % 125 / 1000)


if __name__ == "__main__":
    try:
        main()
    except FileNotFoundError:                   # the window was removed
        pass
