"""uniq [-cd] [files]        leaves out lines that are the same as the one before
-c: show how often each came   -d: only those that came more than once"""
from command import Command

c = Command(__doc__, "cd")


def show(line, count):
    if count and (count > 1 or not c.d):
        print(f"{count:7} {line}" if c.c else line)


last, count = None, 0
for line in c.lines(c.names):
    if line != last:
        show(last, count)
        last, count = line, 0
    count += 1
show(last, count)
c.end()
