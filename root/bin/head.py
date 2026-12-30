"""head [-n 10] [files]      the first lines; head -5 works too"""
from command import Command, text_lines

c = Command(__doc__, "", "n")
count = c.number("n", 10)
for name, f in c.inputs(c.names):
    if len(c.names) > 1:
        print(f"==> {name} <==")
    if count > 0:
        for i, line in enumerate(text_lines(f), 1):
            print(line)
            if i == count:
                break
c.end()
