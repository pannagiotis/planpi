"""date [format]             shows the date and time; the format is like %d.%m.%Y %H:%M"""
import time

from command import Command

c = Command(__doc__)
print(time.strftime(" ".join(c.names) or "%a %d %b %Y  %H:%M:%S"))
