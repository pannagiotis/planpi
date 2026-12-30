"""find [folders] [-name pattern] [-type f|d]     lists everything below the folders
find /lib -name "*.py"        the quotes keep the shell from replacing the *"""
import fnmatch
import os
import sys

from command import Command

args, pattern, kind = sys.argv[1:], None, None
folders = []
while args:
    a = args.pop(0)
    if a in ("-name", "-type") and args:
        if a == "-name":
            pattern = args.pop(0)
        else:
            kind = args.pop(0)
    else:
        folders.append(a)
c = Command(__doc__, args=folders)


def walk(path):
    folder = os.path.isdir(path)
    if (pattern is None or fnmatch.fnmatchcase(os.path.basename(path), pattern)) and kind in (None, "d" if folder else "f"):
        print(path)
    if folder:
        for name in sorted(os.listdir(path)):
            walk(os.path.join(path, name))


for name in c.names or ["."]:
    if os.path.exists(name):
        walk(name)
    else:
        c.error(f"{name}: no such file or folder")
c.end()
