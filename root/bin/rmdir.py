"""rmdir <folders>      removes empty folders (rm removes full ones, too)"""
import os

from command import Command

c = Command(__doc__, least=1)
for name in c.names:
    try:
        os.rmdir(name)
    except OSError as e:
        c.explain(name, e)
c.end()
