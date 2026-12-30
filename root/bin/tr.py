"""tr <from> <to>            replaces characters of the input: tr a-z A-Z
tr -d <characters>        deletes them"""
from command import Command

c = Command(__doc__, "d", least=1)


def characters(text):
    out, i = [], 0
    text = text.replace("\\n", "\n").replace("\\t", "\t")
    while i < len(text):
        if text[i + 1:i + 2] == "-" and i + 2 < len(text):
            out += [chr(n) for n in range(ord(text[i]), ord(text[i + 2]) + 1)]
            i += 3
        else:
            out.append(text[i])
            i += 1
    return out


source = characters(c.names[0])
if c.d:
    table = {ch: "" for ch in source}
elif len(c.names) == 2 and c.names[1]:
    target = characters(c.names[1])
    table = {ch: target[min(i, len(target) - 1)] for i, ch in enumerate(source)}
else:
    c.usage()
for line in c.lines([]):
    print("".join(table.get(ch, ch) for ch in line + "\n"), end="")
