"""saveas.py WINDOW NAME: asks the user where a file of a limited program goes, and puts it there.

The desktop starts it for a program that may not write where the user wants, such as the browser: that one puts
the file "save as" into the folder of its window, with a name to begin with, and what is to be saved into ".save as".
What became of it, it finds in "saved as". WINDOWS.md, "Saving for limited programs", has more."""
import os
import sys

import planpi
from choosing import choose, free_name
from saving import explain, store
from window import dialog

LARGEST = 8 << 20
LAST = "/tmp/saved-in"                          # the folder of the last one


def last():
    try:
        with open(LAST) as f:
            folder = f.read(500).strip()
        return folder if os.path.isdir(folder) else None
    except (OSError, ValueError):
        return None


def ask(window, name):
    """Returns what to tell the program."""
    file = window + "/.save as"
    try:
        if os.stat(file).st_size > LARGEST:
            return "Not saved: it is too large"
        with open(file, "rb") as f:             # at once: the window may be closed while the user is choosing
            data = f.read()
        os.remove(file)
    except (OSError, MemoryError) as e:
        return f"Not saved: {e}"
    # the name is from a program that isn't trusted, and maybe from a page
    name = "".join(c for c in name if c >= " " and c not in "/\x7f").strip().lstrip(".")[:100] or "file"
    who = next((t[1] for t in planpi.tasks() if t[0] == planpi.owner(window)), "").rpartition(".")[0].capitalize()
    folder = last() or "/home/downloads"
    name = free_name(folder, name)
    while True:
        path = choose(f"Save as ({who})" if who else "Save as", "Save", folder, save=name)
        if not path:
            return "Not saved"
        try:
            store(path, data)
            break
        except OSError as e:
            dialog("Save as", explain(path, e))
            folder, name = os.path.dirname(path), os.path.basename(path)
    try:
        os.makedirs("/tmp", exist_ok=True)
        planpi.replace(LAST, None, os.path.dirname(path))
    except OSError:
        pass
    return "Saved as " + path


if __name__ == "__main__":
    if len(sys.argv) != 3 or not sys.argv[1].startswith("/windows/"):
        sys.exit(print(__doc__))
    said = ask(*sys.argv[1:])
    try:
        if os.path.isdir(sys.argv[1]):
            planpi.replace(sys.argv[1] + "/saved as", None, said)
    except OSError:
        pass                                    # the window is gone
