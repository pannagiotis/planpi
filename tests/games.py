"""The games in /apps/Games: their rules, and that they can be played."""
import os, re, shutil, sys, time

from smoke import VM, check
from desktop import Mouse
from term9 import out

RULES = r'''
import sys, random, time
sys.path.insert(0, "/apps/Games")
import four_in_a_row as four, blocks, games

def after(moves, first=0):
    g = four.Game(first)
    for m in moves: g.play(int(m) - 1)
    return g
print("LINES", len(four.LINES))
print("WINS", [after(m).winner() for m in ("1213141", "1122334", "12233434454", "76655454434", "121212", "2131415")])
g = after("111111")
print("FULL", g.can(0), g.can(1), g.can(-1), g.can(7), g.winner())
draw = after("547125662261271266215743771576315353334444")
print("DRAW", len(draw.moves), draw.winner())
print("NO MORE", after("1213141").can(4), after("2131415").can(4), after("7121314", 1).can(4)); g = after("1213141"); g.back(); print("BACK", g.winner(), g.cells[21], g.heights)
# it takes a win, hinders one, and sees one of two moves
print("THINKS", [four.Thinker(after(m)).best(d) for m, d in (("121314", 2), ("12131", 2), ("4142", 4), ("112233", 1))])
t = time.ticks_ms(); four.Thinker(after("44")).best(42); print("TIME", time.ticks_diff(time.ticks_ms(), t) < 2600)
wins = 0
for n in range(4):
    g = four.Game(n % 2)
    while not g.over():
        g.play(four.Thinker(g).best(3) if g.turn() else random.choice([c for c in range(7) if g.can(c)]))
    wins += g.winner() == 1
print("STRONGER", wins)
# as good as looking at everything
def plain(g, look):
    best = -10 ** 9
    for c in range(7):
        if g.heights[c] == 6: continue
        who = g.turn(); g.play(c)
        if g.four(): v = four.WON + look
        elif len(g.moves) == 42: v = 0
        elif look == 1:
            v = 0
            for line in four.LINES:
                seen = [g.cells[x] for x in line]
                a, b = seen.count(0), seen.count(1)
                if not (a and b): v += four.WORTH[a + 5 * b]
            if who: v = -v
        else: v = -plain(g, look - 1)
        g.back(); best = max(best, v)
    return best
same = 0
for n in range(12):
    g = four.Game(n % 2)
    for _ in range(random.randrange(4, 34)):
        ok = [c for c in range(7) if g.can(c)]
        if ok: g.play(random.choice(ok))
    if g.over(): same += 1; continue
    look = min(3, 42 - len(g.moves)); t = four.Thinker(g, 60000); t.start()
    same += t.round([c for c in range(7) if g.heights[c] < 6], look)[0] == plain(g, look)
print("SAME", same)

b = blocks.Game()
print("BAG", sorted([b.kind] + b.next + b.bag) == list(range(7)))
ok = True
for kind, (size, cells) in enumerate(blocks.SHAPES):
    b = blocks.Game(); b.kind, b.size, b.cells, b.y = kind, size, cells, 5
    b.x = 4
    for left in False, True:
        for _ in range(4): ok &= b.turn(left)
        ok &= sorted(b.cells) == sorted(cells) and (b.x, b.y) == (4, 5)
print("TURNS", bool(ok))
b = blocks.Game(); b.kind, b.size, b.cells = 0, 4, [(2, i) for i in range(4)]; b.x, b.y = -2, 3
print("WALL", b.move(-1), b.turn(), b.x >= 0, b.fits(b.x, b.y, b.cells))
b = blocks.Game(); b.rows[16:] = [[None] + [1] * 9 for _ in range(4)]; b.rows[15][5] = 3
b.kind, b.size, b.cells, b.x, b.y = 0, 4, [(2, i) for i in range(4)], -2, 0
b.move(0, b.floor()); full = b.settle(); b.clear(full)
print("FOUR ROWS", full, b.points, b.cleared, b.rows[19].index(3), sum(c is not None for r in b.rows for c in r), len(b.rows))
b.cleared = 95; print("LEVEL", b.level(), b.pause() < blocks.Game().pause())
b = blocks.Game(); n = 0
while not b.over:
    for _ in range(random.randrange(4)): b.turn(random.random() < .5)
    dx = random.choice((-1, 1))
    for _ in range(random.randrange(6)): b.move(dx)
    b.move(0, b.floor() - b.y); cells = sum(c is not None for r in b.rows for c in r); f = b.settle(); b.clear(f); n += 1
    assert sum(c is not None for r in b.rows for c in r) == cells + 4 - 10 * len(f) or b.over
print("ENDS", 8 < n < 500)
print("SCORES", [games.add_score("probe", p, "x") for p in (5, 9, 7, 0, 7)], games.scores("probe"))
for p in range(20, 40): games.add_score("probe", p)
print("TEN", len(games.scores("probe")), games.add_score("probe", 1), games.scores("probe")[0])
open("/home/games/probe/scores", "wb").write(b"\xff\n12"); print("DAMAGED", games.scores("probe"))
'''


def games(kernel):
    vm = VM(kernel, "128M")
    try:
        rules(vm)
        four(vm)
        blocks(vm)
        menu(vm)
    finally:
        vm.close()
    vm = VM(kernel, "128M")
    try:
        vm.run("mkdir /home/settings")
        vm.run("write /home/settings/general screen: 800x600")
        vm.run("desktop &")
        time.sleep(2)
        menu(vm, 600)
    finally:
        vm.close()


def shot(vm, name, mouse=None):
    if "SHOTS" in os.environ:
        (mouse or Mouse(vm)).pixels()
        shutil.copy(vm.tmp.name + "/screen.ppm", f"{os.environ['SHOTS']}/{name}.ppm")


def rules(vm):
    vm.put("/home/rules.py", RULES)
    vm.send("python /home/rules.py")
    text = vm.wait("DAMAGED", 200) + vm.prompt()
    for name, right in (("LINES", "69"), ("NO MORE", "False False True"), ("WINS", "[0, 0, 0, 0, None, 0]"), ("FULL", "False True False False None"), ("DRAW", "42 nobody"), ("BACK", "None None [3, 1, 1, 1, 0, 0, 0]"),
                        ("TIME", "True"), ("SAME", "12"), ("BAG", "True"), ("TURNS", "True"), ("WALL", "False True True True"),
                        ("FOUR ROWS", "[16, 17, 18, 19] 800 4 5 1 20"), ("LEVEL", "10 True"), ("ENDS", "True"),
                        ("SCORES", "[1, 1, 2, None, 3] [(9, 'x'), (7, 'x'), (7, 'x'), (5, 'x')]"), ("TEN", "10 None (39, '')"), ("DAMAGED", "[]")):
        check("games: " + name.lower(), f"\n{name} {right}\r" in text, text)
    check("games: thinks", re.search(r"THINKS \[0, 0, \d, [03]\]", text), text)
    check("games: the computer is better than chance", re.search(r"STRONGER [34]\r", text), text)


def until(vm, what, right, times=60):
    for _ in range(times):
        if right():
            return check("games: " + what, True)
        time.sleep(0.2)
    shot(vm, "wrong")
    check("games: " + what, False, vm.run("ps") + vm.run("ls -l /windows") + vm.run("cat /home/games/four/moves"))


def four(vm):
    moves = lambda: out(vm, "cat /home/games/four/moves").split()
    says = lambda: out(vm, "cat '/windows/Four in a row/says/contents'").strip().split("\n")[-1]
    tell = lambda *events: [vm.run(f"echo {e} >> '/windows/Four in a row/events'") for e in events]
    discs = lambda color: out(vm, "cat '/windows/Four in a row/board/contents'").count(f" 50 50 {color} 25")
    vm.run("desktop &")
    time.sleep(2)
    vm.run("/apps/Games/four_in_a_row.py &")
    until(vm, "four in a row begins", lambda: says() == "Red's turn")
    tell("press 40 200 board")
    until(vm, "a click on a column", lambda: moves()[4:] == ["1"] and says() == "Yellow's turn")
    tell("key 50", "key 49", "key 50", "key 49", "key 50")
    until(vm, "keys", lambda: moves()[4:] == list("121212"))
    check("games: both have discs", (discs("#D93A3A"), discs("#F2C530")) == (3, 3))
    tell("click undo", "key 56", "press 900 20 board", "press 2 20 board", "key 50")
    until(vm, "a move back, and places beside the board", lambda: moves()[4:] == list("121212"))
    tell("key 49", "key 51")
    until(vm, "red wins, and that is the end", lambda: says() == "Red wins!" and moves()[4:] == list("1212121"))
    shot(vm, "four")
    tell("close")
    until(vm, "closed", lambda: "four_in" not in out(vm, "ps"))
    vm.run("/apps/Games/four_in_a_row.py &")
    until(vm, "the game of the last time", lambda: says() == "Red wins!")
    tell("click new")
    until(vm, "then yellow begins", lambda: says() == "Yellow's turn" and moves() == ["players:", "two", "first:", "yellow"])
    tell("menu 2 players")
    until(vm, "the computer plays at once, as yellow", lambda: moves()[:4] == ["players:", "normal", "first:", "yellow"] and len(moves()) == 5 and says() == "Your turn")
    tell("click undo")
    tell("key 52", "key 52")
    until(vm, "and answers; what comes too early doesn't count", lambda: len(moves()) == 7 and says() == "Your turn")
    tell("click undo")
    until(vm, "takes back both", lambda: len(moves()) == 5 and says() == "Your turn")
    tell("close")
    until(vm, "closed again", lambda: "four_in" not in out(vm, "ps"))
    vm.put("/home/games/four/moves", "players: nobody\nfirst: red\n1\n1\n1\n1\n1\n1\n1\n2\n")
    vm.run("/apps/Games/four_in_a_row.py &")
    until(vm, "a wrong file: as far as it is right", lambda: says() == "Red's turn" and discs("#D93A3A") == 3)
    # with a real mouse and keyboard
    vm.run("python -c \"import window; window.change('/windows/Four in a row', x=100, y=60)\"")
    time.sleep(1)
    mouse = Mouse(vm)
    n = len(moves())
    mouse.click(104 + 38, 60 + 24 + 24)
    vm.keys("4")
    until(vm, "keys go to the board after a click on a button", lambda: moves()[4:] == ["4"])
    mouse.click(104 + 40, 60 + 24 + 250)
    until(vm, "the mouse", lambda: moves()[4:] == ["4", "1"])
    tell("close")
    until(vm, "closed at last", lambda: "four_in" not in out(vm, "ps"))


def blocks(vm):
    board = lambda: out(vm, "cat /windows/Blocks/board/contents")
    tell = lambda *events: [vm.run(f"echo {e} >> /windows/Blocks/events") for e in events]
    vm.run("/apps/Games/blocks.py &")
    until(vm, "blocks begins", lambda: "Next" in board())
    a = board()
    until(vm, "they fall", lambda: board() != a)
    vm.keys("spc")
    until(vm, "Space drops", lambda: int(re.search(r"#FFFFFF (\d+)", board())[1]) > 20)
    time.sleep(1)
    shot(vm, "blocks")
    tell("key 112")
    until(vm, "Pause", lambda: "Pause\n" in board())
    a = board()
    time.sleep(2)
    check("games: nothing happens then", board() == a)
    vm.run("python -c \"import window; window.change('/windows/Blocks', width=700, height=616)\"")
    tell("resize 700 616")
    until(vm, "another size", lambda: "fill 8 8 300 600 " in board())
    vm.keys("p")
    until(vm, "goes on", lambda: "Pause\n" not in board())
    vm.run("python -c \"import window; window.change('/windows/Blocks', minimized='yes')\"")
    until(vm, "pauses when it can't be seen", lambda: "Pause\n" in board())
    vm.run("python -c \"import window; window.change('/windows/Blocks', minimized=None)\"")
    tell("key 112")
    for _ in range(30):
        if "The end" in board():
            break
        tell("key 32")
        time.sleep(0.2)
    until(vm, "the end", lambda: "The end" in board() and "Number 1 of the best" in board())
    line = out(vm, "cat /home/games/blocks/scores")
    check("games: the points are kept", re.search(r"(?m)^\d+ \d+ 1 20\d\d-\d\d-\d\d\n$", line), line)
    tell("key 110")
    until(vm, "a new one", lambda: "The end" not in board())
    tell("close")
    until(vm, "blocks: closed", lambda: "blocks.py" not in out(vm, "ps"))


def menu(vm, height=768):
    """Games is a menu in the menu, and all of that has room on the screen."""
    rows = out(vm, "ls /apps").count(".py")
    row = min(24, (height - 26 - 8) // (rows + 6))
    mouse = Mouse(vm)
    mouse.click(20, 10)
    mouse.click(40, 26 + 4 + rows * row + row // 2)
    mouse.move(200 + 40, 26 + 4 + rows * row + row // 2)
    shot(vm, f"menu{height}", mouse)
    mouse.click(200 + 40, 26 + 4 + rows * row + row // 2)
    until(vm, f"the menu starts them, {height} pixels", lambda: "Blocks" in out(vm, "ls /windows"))
    vm.run("echo close >> /windows/Blocks/events")
    until(vm, f"closed, {height} pixels", lambda: "Blocks" not in out(vm, "ls /windows"))
    if height < 768:
        mouse.click(20, 10)
        try:
            mouse.click(40, 26 + 4 + (rows + 5) * row + row // 2)       # the last line
        except BrokenPipeError:                 # it is off already
            pass
        check("games: Power off is on a small screen, too", vm.p.wait(20) == 0)


if __name__ == "__main__":
    games(sys.argv[1])
    print("all passed")
