"""Four in a row: for two at this machine, or against the computer.

Click on a column, or press 1 to 7; or choose one with the arrows and let go with Enter, Space or Down.
U takes a move back, N begins a new game. The game is in /home/games/four/moves, a line for each move: it goes on from there
the next time."""
import random
import time

import games
import planpi
from window import Window

COLUMNS, ROWS = 7, 6
CELL, EDGE, TOP = 60, 10, 34                    # pixels; TOP: the row above the board, with the disc that comes next
RED, YELLOW = 0, 1                              # RED is the user when the computer plays
NAMES = "Red", "Yellow"
COLORS = ("#D93A3A", "#F2C530"), ("#B02A2A", "#D0A010")        # discs, and the ring in them
PLAYERS = ("two", "Two players", 0), ("easy", "Computer, easy", 2), ("normal", "Computer, normal", 4), ("hard", "Computer, hard", 42)      # in the file, on the button, moves it looks ahead
PATIENCE = 2000                                 # ms that the computer thinks at most
WON = 100000

# All places for four: a cell is row * 7 + column, row 0 is at the bottom.
LINES = [tuple((r + i * dr) * COLUMNS + c + i * dc for i in range(4)) for r in range(ROWS) for c in range(COLUMNS)
         for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)) if r + 3 * dr < ROWS and 0 <= c + 3 * dc < COLUMNS]
THROUGH = [[n for n, line in enumerate(LINES) if cell in line] for cell in range(ROWS * COLUMNS)]
# What a line is worth for RED that holds a red discs and b yellow ones, at a + 5 * b.
WORTH = [0] * 25
for n, worth in (1, 1), (2, 6), (3, 30), (4, WON):
    WORTH[n], WORTH[5 * n] = worth, -worth


class Late(Exception):
    pass


class Game:
    def __init__(self, first=RED):
        self.first, self.moves = first, []
        self.cells = [None] * (ROWS * COLUMNS)
        self.heights = [0] * COLUMNS

    def turn(self):
        return (self.first + len(self.moves)) % 2

    def can(self, column):
        return 0 <= column < COLUMNS and self.heights[column] < ROWS and not self.over()

    def play(self, column):
        """Returns the cell."""
        cell = self.heights[column] * COLUMNS + column
        self.cells[cell] = self.turn()
        self.heights[column] += 1
        self.moves.append(column)
        return cell

    def back(self):
        column = self.moves.pop()
        self.heights[column] -= 1
        self.cells[self.heights[column] * COLUMNS + column] = None

    def four(self):
        """The cells of the lines that are full, of the last disc."""
        if not self.moves:
            return set()
        column = self.moves[-1]
        cell = (self.heights[column] - 1) * COLUMNS + column
        who = self.cells[cell]
        return {c for n in THROUGH[cell] if all(self.cells[c] == who for c in LINES[n]) for c in LINES[n]}

    def winner(self):
        return self.cells[(self.heights[self.moves[-1]] - 1) * COLUMNS + self.moves[-1]] if self.four() else None if len(self.moves) < ROWS * COLUMNS else "nobody"

    def over(self):
        return self.winner() is not None


class Thinker:
    """Looks for the best move for the one whose turn it is."""

    def __init__(self, game, patience=PATIENCE):
        self.game, self.end, self.seen = game, time.ticks_add(time.ticks_ms(), patience), 0

    def best(self, depth):
        game = self.game
        columns = sorted((c for c in range(COLUMNS) if game.heights[c] < ROWS), key=lambda c: abs(c - 3) + random.random() * 1.5)
        found = columns[0]
        for look in range(1, min(depth, ROWS * COLUMNS - len(game.moves)) + 1):
            self.start()
            try:
                value, found = self.round(columns, look)
            except Late:
                break                           # what the round before found
            columns.remove(found)
            columns.insert(0, found)            # most often it is the best again: then the others are done quickly
            if abs(value) > WON // 2:
                break                           # the end is known
        return found

    def start(self):
        self.heights, self.lines, self.worth = self.game.heights[:], [0] * len(LINES), 0
        for cell, who in enumerate(self.game.cells):
            if who is not None:
                for n in THROUGH[cell]:
                    self.lines[n] += 5 if who else 1
        self.worth = sum(WORTH[n] for n in self.lines)
        self.left = ROWS * COLUMNS - len(self.game.moves)

    def round(self, columns, look):
        who, best, found = self.game.turn(), -2 * WON, columns[0]
        for c in columns:
            value = self.value(c, look, best, 2 * WON, who)
            if value > best:
                best, found = value, c
        return best, found

    def value(self, column, look, least, most, who):
        """What it is worth for who to play this column, if both then play as well as can be seen in look moves."""
        self.seen += 1
        if self.seen & 31 == 0 and time.ticks_diff(self.end, time.ticks_ms()) < 0:
            raise Late
        lines, heights, before = self.lines, self.heights, self.worth
        through = THROUGH[heights[column] * COLUMNS + column]
        disc = 5 if who else 1
        worth, won = before, False
        for n in through:
            old = lines[n]
            lines[n] = new = old + disc
            worth += WORTH[new] - WORTH[old]
            if new == 4 * disc:
                won = True
        heights[column] += 1
        self.left -= 1
        self.worth = worth
        if won:
            value = WON + look                  # rather soon than late
        elif not self.left:
            value = 0
        elif look == 1:
            value = -worth if who else worth
        else:
            best = -2 * WON
            for c in 3, 2, 4, 1, 5, 0, 6:
                if heights[c] < ROWS:
                    v = self.value(c, look - 1, max(best, -most), -least, 1 - who)
                    if v > best:
                        best = v
                        if best >= -least:
                            break
            value = -best
        self.left += 1
        heights[column] -= 1
        for n in through:
            lines[n] -= disc
        self.worth = before
        return value


def load():
    """The game of the last time, as far as it is a right one, and who plays."""
    head, moves = {}, []
    for line in games.lines("four", "moves"):
        name, colon, value = line.partition(": ")
        if colon:
            head[name] = value
        elif line:
            moves.append(line)
    game = Game(YELLOW if head.get("first") == "yellow" else RED)
    for move in moves:
        if move not in ("1", "2", "3", "4", "5", "6", "7") or not game.can(int(move) - 1):
            break
        game.play(int(move) - 1)
    return game, next((i for i, p in enumerate(PLAYERS) if p[0] == head.get("players")), 0)


class Table:
    def __init__(self):
        self.game, self.players = load()
        self.at = 3
        width, height = 2 * EDGE + COLUMNS * CELL, 2 * EDGE + TOP + ROWS * CELL
        self.w = w = Window("Four in a row", width=width, height=height + 48, resizable="no", background="#EEF1F5")
        w.add("button", "new", "New", x=10, y=10, width=56, height=28)
        w.add("button", "undo", "Undo", x=72, y=10, width=56, height=28)
        w.add("button", "players", PLAYERS[self.players][1], x=134, y=10, width=148, height=28, drop="|".join(p[1] for p in PLAYERS))
        w.add("text", "says", x=292, y=16, width=-8, height=16)
        self.board = w.add("drawing", "board", x=0, y=48, width=0, height=0, background="#EEF1F5")
        w.set(focus="board")
        self.show()

    def against(self):
        return PLAYERS[self.players][2]

    def disc(self, x, y, who, r=25):
        return [f"fill {x - r} {y - r} {2 * r} {2 * r} {COLORS[0][who]} {r}", f"fill {x - r + 6} {y - r + 6} {2 * r - 12} {2 * r - 12} {COLORS[1][who]} {r - 6}",
                f"fill {x - r + 8} {y - r + 8} {2 * r - 16} {2 * r - 16} {COLORS[0][who]} {r - 8}"]

    def show(self, falling=None, thinks=False):
        """falling: the cell of a disc that isn't there yet, and the y where it is now."""
        game = self.game
        out = [f"fill {EDGE - 4} {TOP + EDGE - 4} {COLUMNS * CELL + 8} {ROWS * CELL + 8} #2458A8 12"]
        four, winner = game.four(), game.winner()
        for cell, who in enumerate(game.cells):
            x, y = EDGE + cell % COLUMNS * CELL + CELL // 2, TOP + EDGE + (ROWS - 1 - cell // COLUMNS) * CELL + CELL // 2
            if who is None or falling and falling[0] == cell:
                out.append(f"fill {x - 25} {y - 25} 50 50 #EEF1F5 25")
                if falling and falling[0] == cell:
                    out += self.disc(x, falling[1], who)
            else:
                out += self.disc(x, y, who)
                if cell in four:
                    out.append(f"fill {x - 9} {y - 9} 18 18 #FFFFFF 9")
        if winner is None and not thinks and not falling:
            out += self.disc(EDGE + self.at * CELL + CELL // 2, TOP // 2 + 4, game.turn(), 13)
        self.board.text = "\n".join(out)
        if not falling:
            you = self.against() and (winner if winner is not None else game.turn()) == RED
            self.w["says"].text = ("Nobody wins" if winner == "nobody" else "You win!" if you else NAMES[winner] + " wins!") if winner is not None else \
                "I'm thinking" if thinks else "Your turn" if you else NAMES[game.turn()] + "'s turn"

    def keep(self):
        games.keep("four", "moves", ["players: " + PLAYERS[self.players][0], "first: " + NAMES[self.game.first].lower()] + [c + 1 for c in self.game.moves])

    def play(self, column):
        if not self.game.can(column):
            return
        self.at = column
        cell = self.game.play(column)
        self.keep()
        end = TOP + EDGE + (ROWS - 1 - cell // COLUMNS) * CELL + CELL // 2
        y, speed = TOP // 2 + 4, 8
        while y < end:
            self.show((cell, y))
            time.sleep(0.02)
            y, speed = y + speed, speed + 9
        self.show()

    def new(self):
        """The other one begins, unless nothing was played."""
        self.game = Game(1 - self.game.first if self.game.moves else self.game.first)
        self.keep()
        self.show()

    def undo(self):
        """Also takes back what the computer played after it."""
        game = self.game
        left = len(game.moves) - 1
        while self.against() and left >= 0 and (game.first + left) % 2 != RED:
            left -= 1
        if left < 0:
            return
        while len(game.moves) > left:
            game.back()
        self.keep()
        self.show()

    def event(self, e):
        human = not self.against() or self.game.turn() == RED
        if e.kind == "click" and e.name == "new":
            self.new()
        elif e.kind == "click" and e.name == "undo":
            self.undo()
        elif e.kind == "menu" and e.name == "players" and 0 <= e.values[0] < len(PLAYERS):
            self.players = e.values[0]
            self.w["players"].text = PLAYERS[self.players][1]
            self.keep()
            self.show()
        elif e.kind == "press" and e.name == "board" and human:
            self.play((e.values[0] - EDGE) // CELL)
        elif e.kind == "key":
            k = e.values[0]
            if k in (ord("n"), ord("N")):
                self.new()
            elif k in (ord("u"), ord("U")):
                self.undo()
            elif human and ord("1") <= k <= ord("7"):
                self.play(k - ord("1"))
            elif human and k in (planpi.LEFT, planpi.RIGHT):
                self.at = (self.at + (1 if k == planpi.RIGHT else -1)) % COLUMNS
                self.show()
            elif human and k in (10, 13, 32, planpi.DOWN):
                self.play(self.at)
        self.w.set(focus="board")               # not the button that was clicked

    def answer(self):
        """The computer's move. Returns whether it was its turn."""
        if not self.against() or self.game.turn() == RED or self.game.over():
            return False
        self.show(thinks=True)
        self.play(Thinker(self.game).best(self.against()))
        return True

    def run(self):
        self.answer()
        while True:
            seen = planpi.changes(self.w.folder)
            if not seen:
                return
            events = self.w.poll()
            if not events:
                planpi.wait_change(self.w.folder, seen, None)
            while events:
                e = events.pop(0)
                if e.kind == "close":
                    return self.w.close()
                self.event(e)
                if self.answer():               # what was meant for the board meanwhile came too early
                    events = [e for e in events + self.w.poll() if e.kind not in ("press", "key")]


if __name__ == "__main__":
    try:
        Table().run()
    except (FileNotFoundError, KeyError):       # the window was removed
        pass
