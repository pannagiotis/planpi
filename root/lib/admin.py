"""Changes files that only the administrator may change: the user is shown what it is about, and asked for the password.

    admin.write("/lib/x.txt", "text")       PermissionError: the user said no
    admin.remove("/lib/x.txt")

Files that this program may change itself are changed without a question."""
import os

import planpi


def _ask(*args):
    try:
        status = planpi.run("/bin/put.py", *args, admin=True)
    except ValueError:
        raise PermissionError("only the administrator may do that, and it is too long to ask here. Start this program with sudo")
    if status:
        raise OSError(28)


def write(path, text):
    """Replaces the file, or makes it."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not planpi.replace(path, None, text):
            raise OSError(28)
    except PermissionError:
        if planpi.is_far(path):                 # our administrator has no say there
            raise PermissionError("its computer doesn't allow it, or the folder is only to read here: see far -w")
        _ask(path, text)


def remove(path):
    try:
        os.remove(path)
    except PermissionError:
        if planpi.is_far(path):
            raise
        _ask("--remove", path)
