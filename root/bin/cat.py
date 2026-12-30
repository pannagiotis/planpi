"""cat [-n] [files]     shows files, or passes its input on; -n: with line numbers"""
import sys

from command import Command, pieces

c = Command(__doc__, "n")
if c.n:
    for i, line in enumerate(c.lines(c.names), 1):
        print(f"{i:6}  {line}")
else:
    for _, f in c.inputs(c.names):
        for data in pieces(f):
            sys.stdout.buffer.write(data)
c.end()
