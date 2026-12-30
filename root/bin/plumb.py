"""plumb <text>: opens a file, folder, web address or whatever else the rules in /home/settings/plumber know:
plumb letter.docx   plumb https://example.org   plumb notes.txt:12   -n: only says what it would do
plumb --check       looks for mistakes in the rules"""
import os
import sys

import planpi
import plumbing

args = sys.argv[1:]
if not args or "--help" in args:
    sys.exit(print(__doc__))
rules, wrong = plumbing.load()
if args == ["--check"]:
    print(f"{len(rules)} rules in {plumbing.FILE}" + ("" if wrong else ", no mistakes"))
    sys.exit("\n".join(wrong) or 0)
only_say = args[0] == "-n"
text = " ".join(args[only_say:])
found = None
for at in range(len(text)):
    if not at or text[at - 1] == " ":
        found = found or plumbing.find(text, at, os.getcwd())
if not found:
    sys.exit(f"plumb: no rule in {plumbing.FILE} fits {text!r}")
if only_say:
    print(*found.args)
else:
    try:
        planpi.spawn(*found.args)
    except OSError as e:
        sys.exit(f"plumb: cannot start {found.args[0]}: {e}")
