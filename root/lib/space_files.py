"""Spaces: what the names of files mean to the programs that are started in them.

A space is a file in /home/spaces. Each line is a name and what it really is:

    /data: /ftp/files           /data is really /ftp/files
    /lib: /lib read             the same folder, but nothing in it can be changed
    /home/documents: hidden          as if it weren't there
    everything else: hidden     or "read": it can't be changed; or "as usual"
    limits: yes                 programs can only use what is listed here, in user mode: no windows of others, no other programs
    network: internet           with limits: they can connect to public addresses; "yes": to all; without this line: to none

A program is started in one with planpi.spawn(path, space=name). It can't leave it, and what it
starts is in it too.
"""
import os

import planpi

ROOT = "/home/spaces"
CHANGE, READ, HIDDEN = "change", "read", "hidden"
NO_NETWORK, INTERNET, NETWORK = "no", "internet", "yes"
MOST = 24                                       # places in one space, as in the kernel
NEEDED = ("/lib", "/lib", READ), ("/home/settings", "/home/settings", READ), ("/windows", "/windows", CHANGE)      # by programs with windows


class Space:
    """others: CHANGE, READ or HIDDEN, for everything else. places: [(name, what it really is, CHANGE, READ or HIDDEN)].
    limits: None, or which network its limited programs may use: NO_NETWORK, INTERNET or NETWORK."""

    def __init__(self, places=(), others=CHANGE, comments=(), limits=None):
        self.places, self.others, self.comments, self.limits = list(places), others, list(comments), limits

    def put(self, name, real, how, instead_of=None):
        """Adds a place, or changes the one with the name instead_of; ValueError says what is wrong."""
        name, real = good_path(name), None if how == HIDDEN else good_path(real)
        if name == "/":
            raise ValueError("the program's name can't be / itself: use a folder such as /data")
        others = [p for p in self.places if p[0] != instead_of]
        if any(p[0] == name for p in others):
            raise ValueError(f"{name} is in this space already")
        if len(others) >= MOST:
            raise ValueError(f"a space has at most {MOST} places")
        if self.limits:
            check_limited([(name, real, how)])
        self.places = sorted(others + [(name, real, how)], key=lambda p: p[0])

    def remove(self, name):
        self.places = [p for p in self.places if p[0] != name]

    def limit(self, network):
        """Limits its programs, or no longer with None. What isn't listed is hidden then."""
        if network:
            check_limited(self.places)
            self.hide_others()
        self.limits = network

    def hide_others(self):
        """Only what is listed is left, with what programs with windows need."""
        self.others = HIDDEN
        for place in NEEDED:
            if not any(p[0] == place[0] for p in self.places):
                self.put(*place)


def good_path(path):
    path = path.strip()
    if not path.startswith("/"):
        raise ValueError("a path starts with /, such as /data")
    path = os.path.normpath(path)
    if ": " in path or path.endswith((" read", ":")) or any(c < " " for c in path) or len(path.encode()) > 1000 or any(len(part.encode()) > 255 for part in path.split("/")):
        raise ValueError("this path can't be used in a space")
    return path


def check_limited(places):
    """What the kernel refuses with limits: a way to the windows of other programs."""
    for name, real, how in places:
        words = (real or "").split("/")[1:]
        if how == HIDDEN or words[0] == "far" and planpi.is_far(real) or words == ["windows"] or words[0] == "far" and words[2:] == ["windows"]:
            continue
        if words in ([""], ["far"]) or words[0] == "windows" or words[0] == "far" and (len(words) == 2 or words[2] == "windows"):
            if words[0] == "far" and len(words) == 2:
                raise ValueError(f"with limits, a space can't show {real}, unless it is the folder of another computer, and connected: see far")
            raise ValueError(f"with limits, a space can't show {real}: there are the windows of other programs")


def names():
    try:
        return sorted(n for n in os.listdir(ROOT) if n[0] != "." and os.path.isfile(f"{ROOT}/{n}"))
    except OSError:
        return []


def good_name(name):
    name = name.strip()
    if not name or name[0] == "." or "/" in name or any(c < " " for c in name) or len(name.encode()) > 40:
        raise ValueError("a name can't be empty, start with a dot, contain a / or be longer than 40 letters")
    return name


def load(name):
    """A Space. ValueError: the file has a mistake, and no program can be started in it."""
    with open(f"{ROOT}/{name}") as f:
        lines = f.read().split("\n")
    space, limits, network, said = Space(), None, None, set()
    for number, line in enumerate(lines, 1):
        line = line.rstrip(" \r")
        if line.startswith("#"):
            space.comments.append(line)
        elif line:
            left, colon, right = line.partition(": ")
            right = right.strip()
            try:
                if left in ("limits", "network") and left in said:
                    raise ValueError
                said.add(left)
                if left == "limits":
                    limits = {"yes": NO_NETWORK, "no": None}[right]
                elif left == "network":
                    network = {"no": NO_NETWORK, "internet": INTERNET, "yes": NETWORK}[right]
                elif left == "everything else":
                    space.others = {"as usual": CHANGE, "read": READ, "hidden": HIDDEN}[right]
                elif right == "hidden":
                    space.put(left, None, HIDDEN)
                else:
                    how = READ if right.endswith(" read") else CHANGE
                    space.put(left, right[:-5] if how == READ else right, how)
            except (KeyError, ValueError):
                raise ValueError(f"line {number} of {ROOT}/{name} is not right: {line}")
    if network and not limits:
        raise ValueError(f"{ROOT}/{name}: \"network\" needs \"limits: yes\"")
    if limits and space.others != HIDDEN:
        raise ValueError(f"{ROOT}/{name}: with limits, everything else must be hidden")
    if limits:
        check_limited(space.places)
        space.limits = network or limits
    return space


def save(name, space):
    lines = space.comments[:]
    for path, real, how in space.places:
        lines.append(f"{path}: hidden" if how == HIDDEN else f"{path}: {real}{' read' if how == READ else ''}")
    lines.append("everything else: " + {CHANGE: "as usual", READ: "read", HIDDEN: "hidden"}[space.others])
    if space.limits:
        lines += ["limits: yes", "network: " + space.limits]
    os.makedirs(ROOT, exist_ok=True)
    if not planpi.replace(f"{ROOT}/{good_name(name)}", None, "\n".join(lines) + "\n"):
        raise OSError(28)
