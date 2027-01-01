"""What games keep: text files in /home/games, a folder for each game."""
import os

import planpi

ROOT = "/home/games"


def lines(game, name):
    """The lines of a file of this game; none if there is no such file."""
    try:
        with open(f"{ROOT}/{game}/{name}") as f:
            return f.read(100000).split("\n")
    except (OSError, ValueError):
        return []


def keep(game, name, lines):
    """Returns whether that was possible: a game goes on without."""
    try:
        os.makedirs(f"{ROOT}/{game}", exist_ok=True)
        return planpi.replace(f"{ROOT}/{game}/{name}", None, "".join(str(line) + "\n" for line in lines))
    except OSError:
        return False


def scores(game):
    """The best results, the best one first: [(points, the rest of the line)]."""
    out = []
    for line in lines(game, "scores"):
        points, _, rest = line.partition(" ")
        if points.isdigit() and len(points) < 10:
            out.append((int(points), rest))
    return sorted(out, key=lambda s: -s[0])


def add_score(game, points, rest=""):
    """Keeps the best ten. Returns the place of this one, from 1; None if it isn't among them."""
    all = scores(game)
    place = sum(p >= points for p, _ in all)
    if points <= 0 or place >= 10:
        return None
    all.insert(place, (points, rest))
    keep(game, "scores", [f"{p} {r}".rstrip() for p, r in all[:10]])
    return place + 1
