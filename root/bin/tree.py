"""tree [folder]: shows a folder and everything below it."""
import os
import sys

from command import Command


def show(folder, indent):
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if os.path.isdir(path):
            print(f"{indent}{name}/")
            show(path, indent + "    ")
        else:
            print(indent + name)


start = (Command(__doc__).names or [os.getcwd()])[0]
if not os.path.isdir(start):
    sys.exit("no such folder")
print(start)
show(start, "    ")
