"""cut -f 1,3 [-d ,] [files]     columns of each line; they are divided by spaces, or by -d
cut -c 1-10 [files]           characters of each line"""
from command import Command

c = Command(__doc__, "", "fdc")
ranges = []
try:
    for part in (c.f or c.c or c.usage()).split(","):
        first, dash, last = part.partition("-")
        first = int(first or 1)
        ranges.append((first - 1, int(last) if last else 10 ** 9 if dash else first))
        if first < 1:
            raise ValueError
except ValueError:
    c.usage("give columns like 2 or 1,3 or 2-4 or 3-")
for line in c.lines(c.names):
    if c.c:
        print("".join(line[a:b] for a, b in ranges))
    else:
        words = line.split(c.d) if c.d else line.split()
        print((c.d or " ").join(w for a, b in ranges for w in words[a:b]))
c.end()
