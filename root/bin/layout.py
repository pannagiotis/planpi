"""layout [name]             shows the keyboard layouts, or changes to one of them
Which ones there are is set in /home/settings/general; all are in /lib/keyboards."""
import planpi

from command import Command

c = Command(__doc__)
if c.names:
    try:
        planpi.layout(c.names[0])
    except ValueError as e:
        c.error(e)
else:
    for name in planpi.layouts():
        print("*" if name == planpi.layout() else " ", name)
c.end()
