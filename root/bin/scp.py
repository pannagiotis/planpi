"""scp [-r] [-q] [-P PORT] [-i KEY] <from> <to>       copies files from or to another computer
scp [-r] [-q] [-P PORT] [-i KEY] <names> <folder>   copies all of them into the folder

    scp notes.txt ann@192.168.1.5:              into her home there
    scp ann@server:/srv/music/a.mp3 /home       and from there
    scp -r ann@server:projects .                a folder with all that is in it
    scp ann@server:"*.txt" /home/texts          names that fit, there

  -r        folders too
  -q        doesn't show what is copied
  -P PORT   another port than 22
  -i KEY    only this key of those in /home/ssh/keys

A file that exists is replaced. A file here with a : in its name: ./a:b. For several commands, or to look around: sftp"""
import os
import re
import sys

from command import Command
from remote import Copier, Remote, Stop, end, fitting

c = Command(__doc__, "rq", "Pi", least=2)
if c.P and not (c.P.isdigit() and 0 < int(c.P) < 65536):
    c.usage("the port is a number from 1 to 65535")
copier = Copier("scp", c.r, c.q)
made = {}


def place(text):
    """The path here; for something on another computer, once there is a connection."""
    m = re.match(r"(?:([^@\s:/]+)@)?([^@:\s/]+):(.*)$", text)
    if not m:
        return os.path.abspath(text)
    user, host, name = m[1], m[2], m[3]
    if not user or host.startswith("-"):
        c.usage(f"who are you there? Like this: ann@{host}:{name}")
    if (user, host) not in made:
        made[user, host] = Remote("scp", user, host, c.P and int(c.P), c.i)
    return made[user, host].path(name)


status = 1
try:
    target = place(c.names[-1])
    if c.names[-1].endswith("/") and not os.path.isdir(target) and not c.r:
        raise OSError(20, target)
    sources = []
    for name in c.names[:-1]:
        path = place(name)
        try:
            found = fitting(path) if made and path.startswith("/far/scp-") else [path]
        except OSError as e:
            copier.explain(path.rpartition("/")[0], e)
            continue
        if not found:
            copier.error(f"{name}: nothing there fits")
        sources += found
    if sources:
        copier.into(sources, target)
    status = int(copier.failed)
except Stop:
    pass
except OSError as e:
    copier.explain(target, e)
except KeyboardInterrupt:
    print("\nscp: stopped; the last file may not be complete", file=sys.stderr)
    status = 130
finally:
    end()
sys.exit(status)
