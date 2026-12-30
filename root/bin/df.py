"""df                        shows how much room files take, and how much is left"""
import shutil

from command import Command, size_text

Command(__doc__)
total, used, free = shutil.disk_usage("/")
print(f"{size_text(used)} used of {size_text(total)}, {size_text(free)} free ({used * 100 // total}% full)")
