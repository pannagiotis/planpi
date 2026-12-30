"""sudo PROGRAM [ARG...]: runs a program with the administrator's rights, after asking for the password.

In the shell, "sudo" in front of a line is for the whole line, also for commands such as rm, and for > file.
"sudo" alone, in the Terminal: for all lines, until "exit". What other programs may change is in /limits/everyone."""
import os
import sys

import planpi

args = sys.argv[1:]
if not args or args[0] in ("-h", "--help"):
    sys.exit(__doc__)
path = args[0] if args[0].endswith(".py") or "/" in args[0] else f"/bin/{args[0]}.py"
if not os.path.isfile(path):
    sys.exit(f"sudo: there is no program {args[0]}")
try:
    sys.exit(planpi.run(path, *args[1:], admin=True))
except PermissionError as e:
    sys.exit(f"sudo: {e}")
