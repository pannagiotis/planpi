"""Asks for a password; nothing is shown while it is typed."""
import sys

import planpi


def getuser():
    return "user"


def getpass(prompt="Password: ", stream=None):
    if not sys.stdin.isatty():
        return input(prompt)
    print(prompt, end="")
    typed = ""
    while True:
        k = planpi.key()
        if k in (10, 13):
            print()
            return typed
        if k == 3:
            print()
            raise KeyboardInterrupt
        if k == 4 and not typed:
            raise EOFError
        if k == 8:
            typed = typed[:-1]
        elif 32 <= k < planpi.SPECIAL:
            typed += chr(k)
