"""put FILE TEXT: writes a text into a file, in one step. put --remove FILE deletes it.
Programs use it, with the administrator's rights, for single files; see /lib/admin.py."""
import os
import sys

import planpi

args = sys.argv[1:]
if len(args) != 2:
    sys.exit(__doc__)
try:
    if args[0] == "--remove":
        os.remove(args[1])
    else:
        os.makedirs(os.path.dirname(os.path.abspath(args[0])), exist_ok=True)
        planpi.replace(args[0], None, args[1])
except OSError as e:
    sys.exit(f"put: {e}")
