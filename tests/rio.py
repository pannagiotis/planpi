"""rio: the same windows without bar and titles, with a menu for them, and edges to pull."""
import os, re, shutil, sys, time

from smoke import VM, check
from desktop import Mouse


def rio(kernel):
    vm = VM(kernel, "128M")
    try:
        use(vm)
    except BaseException:
        if "SHOTS" in os.environ:
            Mouse(vm).pixels()
            shutil.copy(vm.tmp.name + "/screen.ppm", os.environ["SHOTS"] + "/rio.ppm")
        raise
    finally:
        vm.close()


def use(vm):
    def out(command):
        return vm.run(command).replace("\r", "").split("\n", 1)[1].rsplit("planpi:", 1)[0]

    def until(what, command, pattern):
        for _ in range(25):
            text = out(command)
            if re.search(pattern, text, re.S):
                break
            time.sleep(0.3)
        check("rio: " + what, re.search(pattern, text, re.S), text)

    def place(name="term9"):
        text = out(f"cat '/windows/{name}/contents'")
        return tuple(int((re.search(rf"^{k}: (-?\d+)", text, re.M) or [0, -1])[1]) for k in ("x", "y", "width", "height"))

    def is_at(what, wanted, name="term9"):
        for _ in range(15):
            if place(name) == wanted:
                break
            time.sleep(0.2)
        check("rio: " + what, place(name) == wanted, (place(name), wanted))

    def drag(button, *points):
        m.move(*points[0])
        m.command(f"mouse_button {button}")
        for p in points[1:]:
            m.move(*p)
        m.command("mouse_button 0")
        time.sleep(0.5)

    last = 0

    def menu(x, y, item, edge=False):
        """The right button at a place, and an item of its menu: with a click each, or in one go."""
        nonlocal last
        drag(2, (x, y))
        count = 8 + (item == FIRST or "minimized" in out("cat /windows/*/contents"))
        if edge:
            top = y
        else:
            top = max(0, min(y - 16 - last * 24, 768 - 8 - count * 24))
        m.click(x + 20, top + 4 + item * 24 + 12)
        last = item if item < FIRST else last
        time.sleep(0.3)

    def hold(x, y, item):
        nonlocal last
        m.move(x, y)
        m.command("mouse_button 2", 0.5)
        m.move(x, y + (item - last) * 24)
        m.command("mouse_button 0", 0.4)
        last = item

    def pixel(x, y):
        return m.pixels()[2](x, y)

    NEW, RESIZE, MOVE, DELETE, HIDE, FIRST = range(6)
    BACK, EDGE, PALE, RED = 0x777777, 0x55AAAA, 0x9EEEEE, 0xDD0000
    vm.run("desktop")
    time.sleep(2)
    m = Mouse(vm)
    # there and back
    drag(2, (100, 500))
    m.click(120, 500 + 4 + 4 * 24 + 12)
    until("chosen in the desktop's menu", "cat /home/settings/general", "\nenvironment: rio\n")
    time.sleep(1)
    m.move(5, 700)
    look = m.pixels()[2]
    check("rio: no bar, and grey", look(500, 10) == BACK and look(10, 400) == BACK, hex(look(500, 10)))
    check("rio: an edge", look(341, 500) == EDGE and look(500, 331) == EDGE and look(343, 500) == EDGE and look(344, 500) != EDGE, hex(look(341, 500)))

    # New
    menu(60, 60, NEW)
    m.move(100, 120)
    m.command("mouse_button 2")
    m.move(599, 459)
    look = m.pixels()[2]
    check("rio: one sees what one draws", look(300, 121) == RED and look(101, 300) == RED and look(300, 200) == 0xEEEEEE and look(700, 200) == BACK, hex(look(300, 121)))
    m.command("mouse_button 0")
    until("New", "ls /windows", "term9/")
    is_at("where it was drawn", (100, 120, 492, 332))
    time.sleep(0.5)
    look = m.pixels()[2]
    check("rio: the active one has another edge", look(101, 300) == EDGE and look(900, 332) == PALE, (hex(look(101, 300)), hex(look(900, 332))))
    m.click(300, 300)
    for key in ("p", "w", "d", "ret"):
        m.command("sendkey " + key, 0.1)
    until("it is a term9", "cat /windows/term9/text.txt", "% pwd\n/home\n/home% $")
    menu(60, 60, NEW)
    m.command("sendkey esc")
    drag(2, (20, 600), (300, 740))
    check("rio: Esc ends it", "term9 2" not in out("ls /windows"))

    # a red edge shows where it will be; the window comes when the button is up
    menu(60, 60, MOVE)
    m.move(300, 300)
    m.command("mouse_button 2")
    m.move(500, 350)
    look = m.pixels()[2]
    check("rio: only an edge moves", look(500, 171) == RED and look(101, 300) == EDGE and place() == (100, 120, 492, 332), (hex(look(500, 171)), hex(look(101, 300))))
    m.move(300, 300)
    m.command("mouse_button 0")
    time.sleep(0.5)
    look = m.pixels()[2]
    check("rio: and is gone afterwards", look(700, 171) == BACK and look(101, 300) == EDGE, hex(look(700, 171)))
    drag(1, (599, 300), (640, 300), (599, 300))
    is_at("the same again", (100, 120, 492, 332))

    # only the right button does what was chosen; another one ends it
    red = lambda: any(m.pixels()[2](i, 171) == RED for i in (102, 302, 500))
    for button, name in (1, "left"), (4, "middle"):
        menu(60, 60, MOVE)
        drag(button, (300, 300), (340, 330))
        drag(2, (300, 300), (700, 600))
        is_at(f"not with the {name} button", (100, 120, 492, 332))
        menu(60, 60, NEW)
        drag(button, (620, 500), (900, 740))
        check(f"rio: nothing is drawn with the {name} button", "term9 2" not in out("ls /windows"))
        menu(60, 60, DELETE)
        drag(button, (300, 300))
        drag(2, (300, 300), (700, 600))
        check(f"rio: nor closed with the {name} button", "term9/" in out("ls /windows"))
    menu(60, 60, MOVE)
    m.move(300, 300)
    m.command("mouse_button 2")
    m.move(500, 350)
    m.command("mouse_button 3")
    check("rio: another button ends the move", not red())
    m.command("mouse_button 0")
    is_at("and it stays where it was", (100, 120, 492, 332))
    menu(60, 60, NEW)
    m.move(620, 500)
    m.command("mouse_button 2")
    m.move(900, 740)
    m.command("mouse_button 3")
    m.command("mouse_button 0", 0.5)
    check("rio: and the drawing", "term9 2" not in out("ls /windows") and pixel(621, 600) != RED and pixel(700, 600) != 0xEEEEEE)

    # one press for the menu, as in Plan 9
    hold(60, 400, MOVE)
    drag(2, (300, 300), (310, 320))
    is_at("press, move, let go", (110, 140, 492, 332))
    hold(60, 400, MOVE)
    drag(2, (310, 320), (300, 300))
    is_at("what was last is under the pointer", (100, 120, 492, 332))
    drag(2, (60, 400), (800, 60))
    drag(2, (300, 300), (700, 600))
    is_at("let go beside the menu", (100, 120, 492, 332))

    # the edges
    drag(1, (599, 300), (649, 310))
    is_at("the right edge", (100, 120, 542, 332))
    drag(1, (101, 121), (81, 101))
    is_at("a corner", (80, 100, 562, 352))
    drag(1, (300, 101), (310, 141))
    is_at("the upper edge", (80, 140, 562, 312))
    drag(2, (300, 141), (330, 121))
    is_at("the right button moves", (110, 120, 562, 312))

    # the menu, for a window that is chosen then
    menu(30, 600, MOVE)
    drag(2, (300, 300), (290, 280))
    is_at("Move", (100, 100, 562, 312))
    menu(30, 580, RESIZE)
    drag(2, (300, 300))
    drag(2, (50, 50), (449, 349))
    is_at("Resize", (50, 50, 392, 292))
    until("its program knows it", "cat /windows/term9/text/contents", "act: Run or open")
    menu(30, 580, HIDE)
    drag(2, (300, 200))
    until("Hide", "cat /windows/term9/contents", "minimized: yes")
    m.move(5, 700)
    check("rio: it can't be seen", pixel(300, 200) == BACK)
    menu(30, 540, FIRST)
    until("its name in the menu brings it back", "cat /windows/term9/contents", "^(?!.*minimized)")
    menu(30, 580, DELETE)
    drag(2, (10, 500))
    m.click(300, 200)
    check("rio: Delete, but no window", "term9/" in out("ls /windows"))

    # and for the one whose edge it was opened on
    menu(51, 200, MOVE, True)
    drag(2, (200, 200), (250, 220))
    is_at("Move from an edge", (100, 70, 392, 292))
    menu(101, 200, RESIZE, True)
    drag(2, (60, 60), (559, 399))
    is_at("Resize from an edge", (60, 60, 492, 332))

    # inside, and programs
    vm.run("write /windows/term9/do calculator")
    until("a program inside", "cat /windows/Calculator/contents", "x: 60\n.*y: 60|y: 60\n.*x: 60")
    time.sleep(0.5)
    size = place("Calculator")[2:]
    drag(1, (61, 90), (81, 100))
    is_at("an edge moves what has one size", (80, 70) + size, "Calculator")
    m.command("sendkey alt-f4")
    until("the end of it", "ls /windows", "^(?!.*Calculator)")
    is_at("the text is back", (80, 70, 492, 332))
    vm.run("space look-only /apps/term9.py &")
    until("a window of a space", "cat '/windows/term9 2/contents'", "space: look-only.*pid|pid.*space: look-only")
    time.sleep(1)
    look = m.pixels()[2]
    x, y = next(((i, j) for j in range(700) for i in range(900) if look(i, j) == 0xB06020), (0, 0))
    strip = [look(i, y + 12) for i in range(x + 8, x + 200)]
    check("rio: shows its name", look(x + 2, y + 100) == 0xB06020 and 0xFFFFFF in strip and strip.count(0xB06020) > 80, (x, y, hex(look(x + 2, y + 100))))
    vm.run("write '/windows/term9 2/events' close")
    until("closed", "ls /windows", "^(?!.*term9 2)")

    # filling the screen, in both
    m.click(200, 200)
    m.command("sendkey meta_l-up", 0.5)
    until("Super and Up", "cat /windows/term9/contents", "inside: 1016 760")
    vm.run("python -c \"import settings; settings.change('environment', 'desktop')\"")
    until("the desktop: the same window", "cat /windows/term9/contents", "inside: 1022 717")
    time.sleep(0.5)
    check("rio: the bar is back", pixel(500, 12) != BACK and pixel(500, 12) != EDGE)
    m.command("sendkey meta_l-down", 0.5)
    vm.run("python -c \"import settings; settings.change('environment', 'rio')\"")
    time.sleep(1)
    is_at("nothing has moved", (80, 70, 492, 332))
    check("rio: its program goes on", "calculator" in out("cat /windows/term9/text.txt"))
    menu(81, 300, DELETE, True)
    until("Delete from an edge", "ls /windows", "^(?!.*term9)")
    m.move(30, 700)
    m.command("sendkey meta_l", 0.5)
    m.command("sendkey esc")
    check("rio: the system is fine", "desktop.py" in vm.run("ps") and "Terminal/" in vm.run("ls /windows"))


if __name__ == "__main__":
    rio(sys.argv[1])
