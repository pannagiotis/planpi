"""tee [-a] <files>          passes its input on, and writes it to files; -a: at their end"""
import sys

from command import Command, pieces

c = Command(__doc__, "a", least=1)
files = []
for name in c.names:
    try:
        files.append(open(name, "ab" if c.a else "wb"))
    except OSError as e:
        c.explain(name, e)
for data in pieces(sys.stdin.buffer):
    for f in files:
        f.write(data)
    sys.stdout.buffer.write(data)
c.end()
