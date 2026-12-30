"""touch <files>        creates empty files, or sets the time of existing ones to now"""
import os

from command import Command

c = Command(__doc__, least=1)
for name in c.names:
    try:
        if os.path.isdir(name):
            raise OSError(21)
        with open(name, "ab") as f:
            f.write(b"")
    except OSError as e:
        c.explain(name, e)
c.end()
