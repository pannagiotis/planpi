"""mv [-nv] <from> <to>           moves or renames a file or folder
mv [-nv] <names> <folder>       moves them into the folder
-n: leave files that exist as they are; -v: show what is moved"""
import os

from command import Command, destination, inside, move_tree

c = Command(__doc__, "nv", least=2)
target = c.names.pop()
if len(c.names) > 1 and not os.path.isdir(target):
    c.usage(f"{target} is not a folder")
for source in c.names:
    to = destination(source, target)
    try:
        if not os.path.exists(source):
            raise OSError(2)
        if inside(to, source):
            c.error(f"{source}: cannot move it onto or into itself")
        elif not (c.n and os.path.exists(to)):
            move_tree(source, to)
            if c.v:
                print(source, "->", to)
    except OSError as e:
        c.explain(to if e.errno == 13 and os.path.exists(source) else source, e)
c.end()
