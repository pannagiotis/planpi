"""What fits a text that the user points at: the rules in /home/settings/plumber, which says how to write them.

    found = plumbing.find("see https://example.org", 6)
    if found:
        planpi.spawn(*found.args)

/bin/desktop.py and /bin/plumb.py use this. It only looks: whoever calls it opens something."""
import os
import re

import planpi

FILE = "/home/settings/plumber"
KNOWN = {"rule", "text", "file", "folder", "ends", "smaller", "open", "show", "window", "from"}
AROUND = 500                                    # characters on each side that a pattern gets to see
NAMES = [re.compile(p) for p in (r'"([^"]+)"', r"'([^']+)'", r"^(?: *\d+|folder)  (.+?)/?\s*$", r"([^\s\"'<>|*?;,()\[\]{}]+)")]     # the third: from ls
_known = -1, [], []


class Found:
    """label: for a menu. args: the program and what it gets. file: the file or folder, or None.
    same: a window that the program has already is wanted."""

    def __init__(self, label, args, file, same):
        self.label, self.args, self.file, self.same = label, args, file, same


def load():
    """(rules, mistakes); rules are dicts."""
    global _known
    seen = planpi.changes(FILE)
    if seen == _known[0]:
        return _known[1:]
    rules, wrong, rule = [], [], {}
    try:
        with open(FILE) as f:
            lines = f.read().split("\n")
    except (OSError, UnicodeError):
        lines = []
    for number, line in enumerate(lines + [""], 1):
        if line[:1] == "#":
            continue
        if line.strip():
            key, colon, value = line.partition(":")
            key = key.strip()
            if not colon or key not in KNOWN:
                wrong.append(f"line {number}: {line.strip()[:40]!r} is nothing that a rule has")
            else:
                rule[key] = value.strip()
            continue
        if not rule:
            continue
        name = rule.get("rule") or f"the one before line {number}"
        try:
            if "text" in rule:
                rule["text"] = re.compile(rule["text"])
            elif "here" not in (rule.get("file"), rule.get("folder")):
                raise ValueError('it needs a "text", or "file: here"')
            if not rule.get("open", "").startswith("/"):
                raise ValueError('it needs "open: " and the path of a program')
            rule["smaller"] = int(rule.get("smaller", 0))
            rules.append(rule)
        except (ValueError, re.error) as e:
            wrong.append(f"rule {name!r}: {e}")
        rule = {}
    _known = seen, rules, wrong
    return rules, wrong


def _fill(text, parts):
    """Puts the parts in: $0 to $9, and $file."""
    return re.sub(r"\$(file|\d)", lambda m: parts.get(m[1]) or "", text)


def _there(name, base, folder):
    """The full path of a file or folder with this name, or None. A sentence may go on behind the name."""
    for name in (name, name.rstrip(".,:;!?")):
        if not name or "\0" in name or name[0] != "/" and not base:
            continue
        path = os.path.normpath(os.path.join(base or "/", name))
        try:
            if (os.path.isdir if folder else os.path.isfile)(path):
                return path
        except (OSError, ValueError):
            pass
    return None


def _at(pattern, line, at):
    """What fits a pattern and has the place in it."""
    for m in pattern.finditer(line):
        if m.start() > at:
            return None
        if at < m.end() or at == m.end() == len(line) > m.start():
            return m
    return None


def find(line, at=0, base=None, trusted=True):
    """What to open for the character "at" of a line of text, or None. base: the folder that names belong
    to. trusted: whether the text is one of this machine's own; others have only some of the rules."""
    start = max(0, at - AROUND)
    line, at = line[start:at + AROUND], at - start
    for rule in load()[0]:
        if not trusted and rule.get("from") != "anywhere":
            continue
        parts = {}
        if "text" in rule:
            m = _at(rule["text"], line, at)
            if not m:
                continue
            parts = {str(i): part for i, part in enumerate((m[0],) + m.groups()[:9])}
        kind = "file" if "file" in rule else "folder" if "folder" in rule else None
        path = None
        if kind:
            if rule[kind] == "here":
                names = [m[1] for m in (_at(p, line, at) for p in NAMES) if m]
            else:
                names = [_fill(rule[kind], parts)]
            for name in names:
                path = path or _there(name, base, kind == "folder")
            if not path or "ends" in rule and not path.lower().endswith(tuple(rule["ends"].lower().split())):
                continue
            if rule["smaller"] and os.stat(path).st_size >= rule["smaller"]:
                continue
            parts["file"] = path
            parts.setdefault("0", path)
        # Divided first and filled in then: whatever is in the text, it stays one argument.
        args = [_fill(word, parts) for word in rule["open"].split()]
        if any(arg[:1] == "-" and word[:1] == "$" for arg, word in zip(args, rule["open"].split())):
            continue                            # an option isn't what the rule meant
        label = _fill(rule.get("show") or "Open $file" if path else rule.get("show") or "Open $0", parts)
        return Found(label if len(label) <= 60 else label[:40] + "..." + label[-17:], args, path, rule.get("window") == "same")
    return None
