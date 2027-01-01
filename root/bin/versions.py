"""versions [-d] <file>      the versions of a file in the snapshots, with their dates; -d: also what has changed each time"""
import os

import planpi
import snapshot_files
from command import Command, size_text

c = Command(__doc__, "d", least=1)
for name in c.names:
    found = snapshot_files.versions(name)
    if os.path.exists(name) and not (found and os.path.isfile(name) and snapshot_files.same(found[-1], name)):
        found.append(os.path.abspath(name))
    if not found:
        c.error(f"{name}: it is in no snapshot")
    for i, path in enumerate(found):
        size = "" if os.path.isdir(path) else size_text(os.stat(path).st_size)
        print(f"{snapshot_files.when(path)}  {size:>9}  {path}", flush=True)
        if c.d and i and os.path.isfile(path) and os.path.isfile(found[i - 1]):
            planpi.run("/bin/diff.py", found[i - 1], path)
c.end()
