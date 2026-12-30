"""seq [first] <last>        counts, one number on each line"""
from command import Command

c = Command(__doc__, least=1)
try:
    numbers = [int(n) for n in c.names]
except ValueError:
    c.usage()
for i in range(numbers[0] if len(numbers) > 1 else 1, numbers[-1] + 1):
    print(i)
