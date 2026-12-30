"""less [files]              shows text page by page: ls /lib | less
Space, arrows, Page Up/Down, Home, End: move   /: search   n: next   q: leave"""
import re

import planpi

from command import Command

c = Command(__doc__)
lines = [line.expandtabs(8) for line in c.lines(c.names)]
if c.failed:
    c.end()
top, wanted, message = 0, None, ""
WIDTH = ROWS = 0
rows, starts = [], []                           # starts: the row where each line begins


def fit():
    """Divides the lines for the size that the terminal has now, and stays at the same one."""
    global WIDTH, ROWS, rows, starts, top
    size = planpi.size()
    if size == (WIDTH, ROWS + 1):
        return
    line = next((i for i in range(len(starts) - 1, -1, -1) if starts[i] <= top), 0)
    WIDTH, ROWS = size[0], size[1] - 1
    rows, starts = [], []
    for text in lines:
        starts.append(len(rows))
        rows += [text[i:i + WIDTH] for i in range(0, len(text), WIDTH)] or [""]
    if starts:
        top = starts[line]


def draw():
    for i in range(ROWS):
        planpi.move(0, i)
        text = rows[top + i] if top + i < len(rows) else ""
        print(text + ("\033[K" if len(text) < WIDTH else ""), end="")
    planpi.move(0, ROWS)
    planpi.color(planpi.BLACK, planpi.GREY)
    shown = message or f" {min(top + ROWS, len(rows))} of {len(rows)} lines   q: leave   /: search "
    print(shown[:WIDTH - 1], end="")
    planpi.color()
    print("\033[K", end="")


def ask():
    text = ""
    while True:
        planpi.move(0, ROWS)
        print("/" + text[2 - WIDTH:] + "\033[K", end="")
        k = planpi.key()
        if k == 10:
            return text
        if k in (3, 27):
            return None
        if k == 8:
            text = text[:-1]
        elif 32 <= k < planpi.SPECIAL:
            text += chr(k)


def search():
    global top, message
    for i in range(top + 1, len(rows)):
        if wanted(rows[i]):
            top = i
            return
    message = " not found below this "


planpi.clear()
while True:
    fit()
    top = max(0, min(top, len(rows) - ROWS))
    draw()
    message = ""
    k = planpi.key()
    if k in (ord("q"), 3, 27):
        break
    if k in (planpi.DOWN, 10):
        top += 1
    elif k == planpi.UP:
        top -= 1
    elif k in (planpi.PAGE_DOWN, 32):
        top += ROWS
    elif k == planpi.PAGE_UP or k == ord("b"):
        top -= ROWS
    elif k == planpi.HOME:
        top = 0
    elif k == planpi.END:
        top = len(rows)
    elif k == ord("/"):
        text = ask()
        if text:
            try:
                wanted = re.compile(text, re.I).search
            except re.error:
                wanted = re.compile(re.escape(text), re.I).search
            search()
    elif k == ord("n") and wanted:
        search()
planpi.clear()
