"""Starting other programs, also from one with limits, which can't.

A program that another machine has started runs in a space with limits (see machine_files.py). It can write into
/requests there which program it wants, such as the editor for a file, and /bin/startd.py starts that in the same
space, if it is one of those that the other machine may start. So nobody gets more than they had."""
import json
import os
import time

import planpi

ASKED, ANSWERS = "/requests/asked", "/requests/answers"


class NotStarted(Exception):
    """The text says why."""


def start(path, *args):
    try:
        planpi.spawn(path, *args)
        return
    except PermissionError:
        pass
    if not os.path.isdir("/requests"):
        raise NotStarted("This program has limits, and can't start others")
    number = "%08x" % int.from_bytes(os.urandom(4), "big")
    try:
        planpi.append(ASKED, json.dumps([number, path] + list(args)) + "\n")
        for _ in range(60):
            time.sleep(0.1)
            if os.path.exists(ANSWERS):
                with open(ANSWERS) as f:
                    for line in f.read().split("\n"):
                        if line[:9] == number + " ":
                            if line[9:]:
                                raise NotStarted(line[9:])
                            return
    except OSError:
        pass
    raise NotStarted("It couldn't be started: nobody answers")


def shared_file(name, usual):
    """A small file that several windows of a program use together: usual, or one in /requests with limits."""
    return "/requests/" + name if os.path.isdir("/requests") else usual
