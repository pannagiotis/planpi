"""du [files and folders]    shows how large they are, with everything in them"""
import os

from command import Command, folder_size, size_text

c = Command(__doc__)
for name in c.names or sorted(os.listdir(".")):
    try:
        print(f"{size_text(folder_size(name)):>10}  {name}{'/' if os.path.isdir(name) else ''}")
    except OSError as e:
        c.explain(name, e)
c.end()
