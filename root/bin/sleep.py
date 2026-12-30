"""sleep <seconds>           waits"""
import time

from command import Command

c = Command(__doc__, least=1)
try:
    time.sleep(float(c.names[0]))
except ValueError:
    c.usage()
