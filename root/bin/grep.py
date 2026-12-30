"""grep [-invrlcF] <pattern> [files]     lines in which the pattern is found
-i: ignore case        -n: line numbers     -v: lines without it
-r: also in folders    -l: only file names  -c: only how many
-F: the pattern is plain text, not a regular expression"""
import os
import re
import sys

from command import Command, text_lines

c = Command(__doc__, "invrlcFE", least=1)
pattern = c.names.pop(0)
try:
    search = re.compile(re.escape(pattern) if c.F else pattern, re.I if c.i else 0).search
except re.error as e:
    c.usage(f"the pattern is wrong: {e}")


def files(names):
    for name in names:
        if c.r and os.path.isdir(name):
            yield from files(os.path.join(name, n) for n in os.listdir(name))
        else:
            yield name


names = list(files(c.names or (["."] if c.r else [])))
found = False
for name, f in c.inputs(names):
    prefix = name + ":" if len(names) > 1 or c.r else ""
    count = 0
    for i, line in enumerate(text_lines(f), 1):
        if bool(search(line)) == bool(c.v):
            continue
        count += 1
        if c.l:
            break
        if not c.c:
            print(f"{prefix}{i}:{line}" if c.n else prefix + line)
    if c.c:
        print(f"{prefix}{count}")
    elif c.l and count:
        print(name)
    found = found or count > 0
sys.exit(2 if c.failed else 0 if found else 1)
