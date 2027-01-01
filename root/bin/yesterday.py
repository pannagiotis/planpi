"""yesterday [-c | -d] [-n days] <file>...    where a file is in the last snapshot, or in one so many days ago
                          -c: brings it back from there; -d: shows what has changed since"""
import os
import time

import planpi
import snapshot_files
from command import Command

c = Command(__doc__, "cd", "n", least=1)
before = time.time() - c.number("n", 0) * 86400
among = [s for s in snapshot_files.every() if os.stat(s).st_mtime <= before]
for name in c.names:
    path = os.path.abspath(name)
    there = among[-1] + path if among else None
    if not there or not os.path.exists(there):
        c.error(f"{name}: it isn't in " + (among[-1] if among else "a snapshot: there is none from that time"))
        continue
    try:
        if c.c:
            print(f"{path} is as it was {snapshot_files.when(among[-1])}; how it was until now is in {snapshot_files.bring_back(there)}")
        elif c.d:
            planpi.run("/bin/diff.py", there, path)
        else:
            print(there)
    except OSError as e:
        c.explain(name, e)
c.end()
