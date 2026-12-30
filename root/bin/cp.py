"""cp [-nv] <from> <to>           copies a file or folder
cp [-nv] <names> <folder>       copies them into the folder
-n: leave files that exist as they are; -v: show what is copied"""
import os

from command import Command, copy_tree, destination, inside

c = Command(__doc__, "nvr", least=2)
target = c.names.pop()
if len(c.names) > 1 and not os.path.isdir(target):
    c.usage(f"{target} is not a folder")
for source in c.names:
    to = destination(source, target)
    try:
        if not os.path.exists(source):
            raise OSError(2)
        if inside(to, source):
            c.error(f"{source}: cannot copy it onto or into itself")
        elif not (c.n and os.path.exists(to)):
            copy_tree(source, to)
            if c.v:
                print(source, "->", to)
    except OSError as e:
        c.explain(to if e.errno == 13 and os.path.exists(source) else source, e)
c.end()
