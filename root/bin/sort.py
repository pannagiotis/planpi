"""sort [-rnuf] [-k column] [files]     sorts lines
-r: backwards   -n: by number   -u: each line only once   -f: ignore case
-k 2: by what follows the first space, and so on"""
import re

from command import Command

c = Command(__doc__, "rnuf", "k")
column = c.number("k", 1) - 1
number = re.compile(r"\s*(-?\d+(\.\d*)?)")


def key(line):
    if column > 0:
        words = line.split(None, column)
        line = words[column] if len(words) > column else ""
    if c.f:
        line = line.lower()
    if c.n:
        try:
            return (float(line), line)          # most lines are only a number
        except ValueError:
            match = number.match(line)
            return (float(match.group(1)) if match else 0.0, line)
    return line


lines = list(c.lines(c.names))
if c.u:
    lines = list(dict.fromkeys(lines))
lines.sort(key=key, reverse=bool(c.r))
for line in lines:
    print(line)
c.end()
