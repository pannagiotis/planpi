"""clock &      keeps the current time in the file /clock.txt, for other programs to read"""
import time

from command import Command

Command(__doc__)
while True:
    with open("/clock.txt", "w") as f:
        print(time.strftime("%H:%M:%S"), file=f)
    time.sleep(1)
