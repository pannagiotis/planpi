"""mailget: gets the pictures of one message for /apps/mail.py, which starts it only when the user wants to see them.

/home/mail/pictures/list has what to get, a line for each: a number and an address. Each comes into /home/mail/pictures/NUMBER,
just as it is: what looks into them is /bin/mailpage.py, which can't reach the net.

This one can: so /limits/bin/mailget.py lets it read nothing but that list, and no mail. The servers get no cookies, and aren't told
who asks, nor in which languages. That somebody asks, when, and from where, they do learn."""
import os
import sys
import time

from web.fetch import Fetcher, Problem

FOLDER = "/home/mail/pictures"
AT_ONCE, MOST, LARGEST, ALL = 6, 100, 6 << 20, 24 << 20     # at once; how many; bytes of one, and of all
KINDS = "image/webp,image/png,image/jpeg,image/svg+xml,image/gif;q=0.9"


class Silent(Fetcher):
    def headers(self, accept):
        return {"User-Agent": "Mozilla/5.0", "Accept": accept, "Accept-Encoding": "gzip", "Connection": "keep-alive"}


def main():
    if "--help" in sys.argv:
        return print(__doc__)
    with open(FOLDER + "/list") as f:
        todo = [line.split(" ", 1) for line in f.read().split("\n") if " " in line][:MOST]
    fetcher, flying, left = Silent(lambda: None, ""), [], ALL
    wrong = Problem, OSError, ValueError, MemoryError
    while (todo or flying) and left > 0:
        while todo and len(flying) < AT_ONCE:
            number, url = todo.pop(0)
            if not number.isdigit():
                continue
            try:
                flying.append((number, url, fetcher.ask(url, KINDS), time.ticks_ms()))
            except wrong:
                pass
        if not flying:
            continue
        at = fetcher.first([f[2] for f in flying], 500)
        if at is None:
            for f in [f for f in flying if time.ticks_diff(time.ticks_ms(), f[3]) > 20000]:
                flying.remove(f)
                f[2][0].close()
            continue
        number, url, asked, _ = flying.pop(at)
        try:
            answer = fetcher.get(url, limit=min(LARGEST, left), accept=KINDS, page=False, asked=asked)
        except wrong:
            continue
        except Exception:                       # HTTPException: what came was no answer
            continue
        if answer.status == 200 and answer.data and not answer.cut:
            left -= len(answer.data)
            with open(f"{FOLDER}/{number}", "wb") as f:
                f.write(answer.data)


if __name__ == "__main__":
    main()
