"""snapshot                  keeps how all files are now, in a folder of /snapshots; one is also made each day
snapshot list             which there are
snapshot remove <name>    removes one, such as 2026/1231-1 (needs sudo)
snapshot daily on|off     whether one is made each day"""
import os
import sys

import planpi
import settings
import snapshot_files
from command import Command

c = Command(__doc__)
names = c.names
try:
    if not names:
        print(planpi.snapshot())
    elif names == ["list"]:
        for path in snapshot_files.every():
            print(f"{path[len(snapshot_files.TOP) + 1:]:14} {snapshot_files.when(path)}")
        if settings.load().get("snapshots") == "off":
            print("No snapshot is made each day (snapshot daily on)")
    elif len(names) == 2 and names[0] == "remove":
        path = f"{snapshot_files.TOP}/{names[1]}"
        if path not in snapshot_files.every():
            sys.exit(f"snapshot: there is none called {names[1]} (snapshot list)")
        os.rmdir(path)
    elif len(names) == 2 and names[0] == "daily" and names[1] in ("on", "off"):
        settings.change("snapshots", "daily" if names[1] == "on" else "off")
    else:
        c.usage()
except OSError as e:
    reasons = {28: "the disk has no room for one", 19: "there is no disk that can hold any", 5: "it isn't on the disk"}
    if e.errno not in reasons:
        c.explain(" ".join(names) or "snapshot", e)
        c.end()
    sys.exit(f"snapshot: {reasons[e.errno]}")
