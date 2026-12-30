"""which <names>             shows which file a command runs"""
import os

from command import Command

c = Command(__doc__, least=1)
for name in c.names:
    path = f"/bin/{name}.py"
    if os.path.exists(path):
        print(path)
    else:
        c.error(f"{name}: not a program in /bin (help lists the shell's own commands)")
c.end()
