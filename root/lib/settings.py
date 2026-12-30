"""Reads and changes /home/settings/general, lines of "name: value". Comments and order are kept."""
import planpi

FILE = "/home/settings/general"


def _read(file=None):
    try:
        with open(file or FILE) as f:
            return f.read()
    except (OSError, UnicodeError):
        return ""


def load(file=None):
    """All settings as a dictionary of strings. file: another one that is written like this."""
    out = {}
    for line in _read(file).split("\n"):
        name, colon, value = line.partition(":")
        if colon and name and name[0] != "#" and name not in out:
            out[name] = value.strip()
    return out


def change(name, value):
    while True:
        old = _read()
        lines = old.split("\n")
        for i, line in enumerate(lines):
            if line.startswith(name + ":"):
                lines[i] = f"{name}: {value}"
                break
        else:
            lines.insert(len(lines) - 1 if lines[-1] == "" else len(lines), f"{name}: {value}")
        new = "\n".join(lines)
        if new == old or planpi.replace(FILE, old if old else None, new):
            return
