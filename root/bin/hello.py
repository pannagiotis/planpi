"""hello [name]     says hello"""
import time

from command import Command

who = " ".join(Command(__doc__).names) or "world"
print(f"Hello, {who}! It is {time.strftime('%H:%M:%S')}.")
