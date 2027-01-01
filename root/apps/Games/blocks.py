"""Blocks: they fall, and a full row goes away.

Left and Right move, Up turns, Z turns the other way, Down goes faster, Space drops. P pauses, N begins a new game.
The window can have any size. The best ten results are in /home/games/blocks/scores: points, rows, level, day."""
import random
import time

import games
import planpi
from window import Window

COLUMNS, ROWS = 10, 20
SIDE = 150                                      # pixels at the right, for what comes next and the points
EDGE = 8
COLORS = "#35B8D6", "#E8C22E", "#A04FC8", "#4FB548", "#DB4343", "#3F6BD8", "#E98A2B"
# A shape has a square of this size, in which it turns, and four cells (column, row) in it.
SHAPES = ((4, ((0, 1), (1, 1), (2, 1), (3, 1))), (2, ((0, 0), (1, 0), (0, 1), (1, 1))), (3, ((1, 0), (0, 1), (1, 1), (2, 1))), (3, ((1, 0), (2, 0), (0, 1), (1, 1))),
          (3, ((0, 0), (1, 0), (1, 1), (2, 1))), (3, ((0, 0), (0, 1), (1, 1), (2, 1))), (3, ((2, 0), (0, 1), (1, 1), (2, 1))))
ASIDE = (0, 0), (-1, 0), (1, 0), (0, -1), (-1, -1), (1, -1), (-2, 0), (2, 0)       # tried when there is no room to turn
POINTS = 0, 100, 300, 500, 800                  # for rows that go at once, times the level
REST = 500                                      # ms that a shape can still be moved when it lies on something


class Game:
    """The rules, without a window and without time."""

    def __init__(self):
        self.rows = [[None] * COLUMNS for _ in range(ROWS)]            # colors; row 0 is at the top
        self.points = self.cleared = 0
        self.bag, self.next, self.over = [], [], False
        self.bring()

    def level(self):
        return self.cleared // 10 + 1

    def pause(self):
        """ms until a shape falls by a row."""
        return max(60, int(800 * 0.82 ** (self.level() - 1)))

    def bring(self):
        while len(self.next) < 4:
            if not self.bag:                    # all seven come before one comes again
                self.bag = list(range(len(SHAPES)))
            self.next.append(self.bag.pop(random.randrange(len(self.bag))))
        self.kind = self.next.pop(0)
        self.size, self.cells = SHAPES[self.kind]
        self.x, self.y = (COLUMNS - self.size) // 2, 0
        self.over = not self.fits(self.x, self.y, self.cells)

    def fits(self, x, y, cells):
        for column, row in cells:
            column += x
            row += y
            if not 0 <= column < COLUMNS or row >= ROWS or row >= 0 and self.rows[row][column] is not None:
                return False
        return True

    def move(self, dx, dy=0):
        if not self.fits(self.x + dx, self.y + dy, self.cells):
            return False
        self.x += dx
        self.y += dy
        return True

    def turn(self, left=False):
        last = self.size - 1
        cells = [(r, last - c) if left else (last - r, c) for c, r in self.cells]
        for dx, dy in ASIDE:
            if self.fits(self.x + dx, self.y + dy, cells):
                self.x, self.y, self.cells = self.x + dx, self.y + dy, cells
                return True
        return False

    def lies(self):
        return not self.fits(self.x, self.y + 1, self.cells)

    def floor(self):
        """The y where the shape would stop."""
        y = self.y
        while self.fits(self.x, y + 1, self.cells):
            y += 1
        return y

    def settle(self):
        """The shape stays where it is. Returns the rows that are full; clear() takes them away."""
        for column, row in self.cells:
            if self.y + row < 0:
                self.over = True
            else:
                self.rows[self.y + row][self.x + column] = self.kind
        return [i for i, row in enumerate(self.rows) if None not in row]

    def clear(self, full):
        self.points += POINTS[len(full)] * self.level()
        self.cleared += len(full)
        self.rows = [[None] * COLUMNS for _ in full] + [row for i, row in enumerate(self.rows) if i not in full]
        if not self.over:
            self.bring()


class Table:
    def __init__(self):
        self.w = w = Window("Blocks", width=2 * EDGE + COLUMNS * 24 + SIDE, height=2 * EDGE + ROWS * 24, background="#1B2129")
        self.board = w.add("drawing", "board", x=0, y=0, width=0, height=0, background="#1B2129", menu="Pause|New game")
        w.set(focus="board")
        best = games.scores("blocks")
        self.best = best[0][0] if best else 0
        self.space = time.ticks_add(time.ticks_ms(), -1000)
        self.measure()
        self.new()

    def measure(self):
        width, height = self.w.size()
        self.cell = max(8, min((width - SIDE - 2 * EDGE) // COLUMNS, (height - 2 * EDGE) // ROWS))
        self.settled = None

    def new(self):
        self.game, self.paused, self.place, self.settled = Game(), False, None, None
        self.wait()
        self.show()

    def finish(self):
        """Keeps the points, once."""
        game = self.game
        if game.points:
            day = "%d-%02d-%02d" % tuple(time.localtime())[:3]
            self.place = games.add_score("blocks", game.points, f"{game.cleared} {game.level()} {day}")
            self.best = max(self.best, game.points)

    def square(self, x, y, color, size=None):
        size = size or self.cell
        return f"fill {x + 1} {y + 1} {size - 2} {size - 2} {color} {max(size // 6, 1)}"

    def show(self, full=()):
        game, cell = self.game, self.cell
        across, down = COLUMNS * cell, ROWS * cell
        out = [f"fill {EDGE} {EDGE} {across} {down} #0E1217"]
        side = EDGE + across + 18

        def text(y, size, color, what, x=side):
            out.append(f"text {x} {y} {size} sans-bold {color} {what}")

        def message(what, below):
            out.append(f"fill {EDGE} {EDGE + down // 2 - 44} {across} 76 #2A3340E0 6")
            text(EDGE + down // 2 - 12, 220, "#FFFFFF", what, EDGE + 16)
            text(EDGE + down // 2 + 14, 130, "#AEB8C4", below, EDGE + 16)

        if self.paused:
            message("Pause", "P: go on")        # and nothing is seen, so that nobody plans meanwhile
        else:
            if self.settled is None:
                self.settled = [self.square(EDGE + c * cell, EDGE + r * cell, COLORS[color])
                                for r, row in enumerate(game.rows) for c, color in enumerate(row) if color is not None]
            out += self.settled
            for r in full:
                out.append(f"fill {EDGE} {EDGE + r * cell} {across} {cell} #FFFFFF")
            if not full and not game.over:
                for y, end in (game.floor(), "38"), (game.y, ""):
                    out += [self.square(EDGE + (game.x + c) * cell, EDGE + (y + r) * cell, COLORS[game.kind] + end) for c, r in game.cells if y + r >= 0]
        text(EDGE + 14, 140, "#AEB8C4", "Next")
        for i, kind in enumerate(game.next[:3]):
            out += [self.square(side + c * 16, EDGE + 26 + i * 44 + r * 16, COLORS[kind], 16) for c, r in SHAPES[kind][1]]
        for i, (name, n) in enumerate((("Points", game.points), ("Best", max(self.best, game.points)), ("Rows", game.cleared), ("Level", game.level()))):
            text(EDGE + 180 + i * 46, 130, "#AEB8C4", name)
            text(EDGE + 200 + i * 46, 190, "#FFFFFF", n)
        for i, line in enumerate(("Arrows: move, turn", "Space: drop", "P: pause   N: new")):
            text(EDGE + 390 + i * 18, 115, "#7F8B99", line)
        if game.over:
            message("The end", f"Number {self.place} of the best" if self.place else "N: a new game")
        self.board.text = "\n".join(out)

    def wait(self):
        """Says when the next step is."""
        self.lying = self.game.lies()
        self.due = time.ticks_add(time.ticks_ms(), max(self.game.pause(), REST) if self.lying else self.game.pause())

    def settle(self):
        game = self.game
        full = game.settle()
        self.settled = None
        if full:
            self.show(full)
            time.sleep(0.12)
        game.clear(full)
        self.settled = None
        if game.over:
            self.finish()
        self.wait()

    def step(self):
        if self.game.move(0, 1):
            self.wait()
        else:
            self.settle()

    def pause(self):
        if not self.game.over:
            self.paused = not self.paused
            self.wait()

    def key(self, k):
        game = self.game
        if k in (ord("n"), ord("N")):
            if not game.over:
                self.finish()
            return self.new()
        if k in (ord("p"), ord("P")):
            return self.pause()
        if self.paused or game.over:
            return
        if k == planpi.LEFT:
            game.move(-1)
        elif k == planpi.RIGHT:
            game.move(1)
        elif k in (planpi.UP, ord("x"), ord("X")):
            game.turn()
        elif k in (ord("z"), ord("Z")):
            game.turn(True)
        elif k == planpi.DOWN:
            if game.move(0, 1):
                game.points += 1
                self.wait()
        elif k == 32:
            now = time.ticks_ms()
            held = time.ticks_diff(now, self.space) < 150
            self.space = now
            if not held:                        # one shape for each press, also if the key stays down
                far = game.floor() - game.y
                game.points += 2 * far
                game.move(0, far)
                return self.settle()
        if game.lies() != self.lying:           # it has just come to lie on something, or has left it
            self.wait()

    def run(self):
        while True:
            seen = planpi.changes(self.w.folder)
            if not seen:
                return
            events = self.w.poll()
            for e in events:
                if e.kind == "close":
                    if not self.game.over:
                        self.finish()
                    return self.w.close()
                if e.kind == "key":
                    self.key(e.values[0])
                elif e.kind == "menu" and e.name == "board":
                    self.key(ord("pn"[e.values[0] == 1]))
                elif e.kind == "resize":
                    self.measure()
            stands = self.paused or self.game.over
            if not stands and self.w.get("minimized") == "yes":
                self.pause()
                stands = True
                events = True
            left = time.ticks_diff(self.due, time.ticks_ms())
            if not stands and left <= 0:
                self.step()
            elif not events:
                planpi.wait_change(self.w.folder, seen, None if stands else left / 1000)
                continue
            self.show()


if __name__ == "__main__":
    try:
        Table().run()
    except (FileNotFoundError, KeyError):       # the window was removed
        pass
