"""diff <file> <file>        shows the lines that differ: - only in the first, + only in the second"""
import sys

from command import Command

c = Command(__doc__, least=2)
a, b = (list(c.lines([name])) for name in c.names[:2])
if c.failed:
    sys.exit(2)
start = 0
while start < len(a) and start < len(b) and a[start] == b[start]:
    start += 1
end = 0
while end < len(a) - start and end < len(b) - start and a[-1 - end] == b[-1 - end]:
    end += 1
x, y = a[start:len(a) - end], b[start:len(b) - end]
if len(x) * len(y) > 1000000:
    pairs = []                                  # too much to compare: all of it differs
else:
    # The longest common sequence of lines: best[i][j] is its length in x[i:], y[j:].
    best = [[0] * (len(y) + 1)]
    for line in reversed(x):
        row, below = [0] * (len(y) + 1), best[-1]
        for j in range(len(y) - 1, -1, -1):
            row[j] = below[j + 1] + 1 if line == y[j] else max(below[j], row[j + 1])
        best.append(row)
    best.reverse()
    pairs, i, j = [], 0, 0
    while i < len(x) and j < len(y):
        if x[i] == y[j]:
            pairs.append((i, j))
            i, j = i + 1, j + 1
        elif best[i + 1][j] >= best[i][j + 1]:
            i += 1
        else:
            j += 1
i = j = 0
for to_i, to_j in pairs + [(len(x), len(y))]:
    if i < to_i or j < to_j:
        print(f"line {start + i + 1}:")
    for line in x[i:to_i]:
        print("- " + line)
    for line in y[j:to_j]:
        print("+ " + line)
    i, j = to_i + 1, to_j + 1
sys.exit(1 if x or y else 0)
