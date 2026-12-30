"""space: runs programs with folders that are really somewhere else, only readable, or hidden.

space                          the spaces there are
space NAME                     what is different in one
space NAME PROGRAM [ARG...]    runs a program in it, such as: space look-only rm /home/settings

A space is a file in /home/spaces; "edit /home/spaces/NAME" changes it, and so does Spaces in the menu of the desktop."""
import os
import sys

import planpi
import space_files as spaces

NETWORKS = {spaces.NO_NETWORK: "without network", spaces.INTERNET: "and can use the internet", spaces.NETWORK: "and can use the network"}
args = sys.argv[1:]
if args[:1] == ["--help"]:
    sys.exit(print(__doc__))
if not args:
    for name in spaces.names():
        print(name)
    if planpi.space():
        print("This is the space", planpi.space())
    sys.exit()
try:
    space = spaces.load(args[0])
except OSError:
    sys.exit(f"space: there is no space {args[0]}")
except ValueError as e:
    sys.exit(f"space: {e}")
if len(args) == 1:
    for path, real, how in space.places:
        print(f"{path:20} {'is hidden' if how == spaces.HIDDEN else 'is ' + real + (', only for reading' if how == spaces.READ else '')}")
    print(f"{'everything else':20} {'is hidden' if space.others == spaces.HIDDEN else 'can only be read' if space.others == spaces.READ else 'is as usual'}")
    if space.limits:
        print(f"{'programs':20} are limited, {NETWORKS[space.limits]}")
    sys.exit()
program = args[1]
path = program if program.endswith(".py") or "/" in program else f"/bin/{program}.py"
if not os.path.isfile(path):
    sys.exit(f"space: there is no program {program}")
try:
    sys.exit(planpi.run(path, *args[2:], space=args[0]))
except PermissionError:
    sys.exit("space: a program in a space can't use another one")
except ValueError as e:
    sys.exit(f"space: {e}")
