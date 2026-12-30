"""tail [-n 10] [files]      the last lines; tail -5 works too"""
from command import Command, text_lines

c = Command(__doc__, "", "n")
count = max(c.number("n", 10), 0)
for name, f in c.inputs(c.names):
    if len(c.names) > 1:
        print(f"==> {name} <==")
    last = []
    for line in text_lines(f):
        last.append(line)
        if len(last) > count + 1000:
            last = last[-count:] if count else []
    for line in last[-count:] if count else ():
        print(line)
c.end()
