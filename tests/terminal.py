"""The terminal: copying, pasting, scrolling back, other sizes. The bar's clock, and the calendar."""
import os, re, shutil, sys, time

from smoke import VM, check
from desktop import Mouse


def terminal(kernel):
    vm = VM(kernel, "128M")
    try:
        use(vm)
    except BaseException:
        if "SHOTS" in os.environ:
            Mouse(vm).pixels()
            shutil.copy(vm.tmp.name + "/screen.ppm", os.environ["SHOTS"] + "/terminal.ppm")
        raise
    finally:
        vm.close()


def use(vm):
    vm.put("/info.py", "import planpi, shutil, sys\nprint('size', planpi.size(), shutil.get_terminal_size().columns)\n")
    vm.put("/clip.py", "print('CLIP' + open('/clipboard').read().replace('planpi:/>', 'PROMPT') + 'END')\n")
    vm.put("/lines.py", "for i in range(100): print('line', i, 'abcdefgh ' * (12 if i % 10 == 0 else 1))\n")
    vm.put("/keys.py", "import planpi\nplanpi.move(0, 2)\nprint('READY')\nk = planpi.key()\nprint('RESIZED' if k == planpi.RESIZED else k, planpi.size())\n")
    vm.run("desktop")
    time.sleep(2)
    m = Mouse(vm)
    X, Y = 341, 330 + 24                                        # the first character

    def at(column, row):
        return X + column * 8, Y + row * 16 + 8

    def clipboard():
        return vm.run("/clip.py").partition("CLIP")[2].rpartition("END")[0].replace("\r", "").replace("PROMPT", "planpi:/>")

    def chosen(x, y, item):
        m.move(x, y)
        m.command("mouse_button 2")
        m.command("mouse_button 0")
        time.sleep(0.4)
        m.click(x + 20, y + 4 + item * 24 + 12)

    # what is on the screen: the prompt is in the first row after "clear"
    vm.run("clear")
    vm.run("echo one two/three.txt four")
    m.click(*at(10, 1), 2)
    vm.keys("ctrl-c")
    time.sleep(0.5)
    out = clipboard()
    check("terminal: double click and Ctrl+C", out == "two/three.txt", out)
    vm.run("clear")
    vm.run("echo first line")
    vm.run("echo second")
    m.drag(at(2, 1), at(6, 2), at(3, 3))
    vm.keys("ctrl-shift-c")
    time.sleep(0.5)
    out = clipboard()
    check("terminal: marked with the mouse", out == "rst line\nplanpi:/> echo second\nsec", out)

    vm.run("write /clipboard echo pasted")
    vm.keys("ctrl-v")
    time.sleep(0.4)
    vm.keys("ret")
    check("terminal: Ctrl+V", "pasted" in vm.wait("\npasted\r\n", 5))
    vm.prompt()
    chosen(*at(30, 20), 0)
    time.sleep(0.4)
    vm.keys("ret")
    check("terminal: Paste in the menu", "pasted" in vm.wait("\npasted\r\n", 5))
    vm.prompt()
    vm.put("/two", "echo a\necho b\n")
    vm.run("cp /two /clipboard")
    before = vm.run("clear")
    vm.keys("ctrl-shift-v")
    time.sleep(0.6)
    vm.keys("esc")
    time.sleep(0.3)
    out = vm.run("echo c")
    check("terminal: several lines aren't run without asking", "\na\r" not in out and "\nc\r" in out, out)
    vm.keys("ctrl-shift-v")
    time.sleep(0.6)
    vm.keys("down", "ret")
    out = vm.wait("echo b", 5)
    vm.keys("ret")
    check("terminal: but then all of them", re.search(r"\na\r\n.*echo b", out, re.S), out)
    vm.wait("\nb\r\n", 5)
    vm.prompt()
    vm.put("/clip2", "def f():\n    if 1:\n        return 'indented'\n\nprint(f())\n")
    vm.run("cp /clip2 /clipboard")
    vm.keys(*"python", "ret")
    vm.wait(">>> ", 10)
    vm.keys("ctrl-v")
    time.sleep(0.6)
    vm.keys("down", "ret")
    time.sleep(0.8)
    vm.keys("ret")
    check("terminal: Python code keeps its indentation", "\nindented" in vm.wait("indented\r\n", 6))
    vm.keys("ctrl-d")
    vm.prompt()

    # Ctrl+C without anything marked still stops a program
    vm.keys(*"sleep", "spc", *"30", "ret")
    time.sleep(0.8)
    vm.keys("ctrl-c")
    vm.prompt()
    check("terminal: Ctrl+C stops a program", True)

    # scrolling back
    vm.run("clear")
    vm.run("/lines.py")
    m.move(600, 500)
    for _ in range(12):
        m.command("mouse_move 0 0 1")
    m.click(*at(6, 8), 2)
    vm.keys("ctrl-c")
    time.sleep(0.5)
    out = clipboard()
    check("terminal: the wheel scrolls back", out.isdigit() and 30 < int(out) < 70, out)
    vm.run("/lines.py")
    chosen(*at(40, 10), 1)
    vm.keys("ctrl-c")
    time.sleep(0.5)
    out = clipboard()
    whole = "line 90 " + "abcdefgh " * 12
    check("terminal: Select all has old lines, and long ones in one piece", "line 0 abc" in out and whole.rstrip() + "\n" in out, out[-900:])

    # other sizes
    check("terminal: 80 x 24 at first", "size (80, 24) 80" in vm.run("/info.py"))
    width, height = 480, 240
    m.drag((X + 640 - 5, Y + 384 - 5), (900, 640), (X + width - 5, Y + height - 5))
    time.sleep(0.6)
    out = vm.run("/info.py")
    check("terminal: smaller", "size (60, 15) 60" in out, out)
    vm.run("/lines.py")
    chosen(*at(40, 10), 1)
    vm.keys("ctrl-c")
    time.sleep(0.5)
    m.drag((X + 100, Y - 12), (X - 200, 90 - 12))
    X, Y = X - 300, 90
    m.drag((X + width - 5, Y + height - 5), (700, 500), (X + 800 - 5, Y + 480 - 5))
    time.sleep(0.6)
    out = vm.run("/info.py")
    check("terminal: larger", "size (100, 30) 100" in out, out)
    chosen(*at(40, 10), 1)
    vm.keys("ctrl-c")
    time.sleep(0.5)
    out = clipboard()
    check("terminal: long lines are divided again", whole.rstrip() + "\n" in out, out[-900:])
    m.click(*at(50, 10))
    vm.keys("slash", *"keys", "dot", *"py", "ret")
    vm.wait("READY", 6)
    m.click(X + 200, Y - 12, 2)                                 # the title: the whole screen
    out = vm.wait(")", 6)
    check("terminal: a program is told of the size", "RESIZED (127, 44)" in out or "RESIZED (127, 4" in out, out)
    vm.prompt()
    long = "echo " + "0123456789" * 14
    vm.run("write /clipboard " + long)
    vm.keys("ctrl-v")
    time.sleep(0.5)
    vm.keys("home", "end", "backspace", "x", "ret")
    out = vm.wait("8x\r\n", 6)
    vm.prompt()
    chosen(400, 400, 1)
    vm.keys("ctrl-c")
    time.sleep(0.5)
    out = clipboard()
    check("terminal: a long command in one piece", "> " + long[:-1] + "x\n" in out, out[-600:])
    vm.keys("e", "d", "i", "t", "spc", *"new", "ret")
    time.sleep(1.5)
    width, height, pixel = m.pixels()
    check("terminal: edit fills it", pixel(1000, 60) == 0xC8CCD0, hex(pixel(1000, 60)))
    vm.keys("ctrl-q")
    vm.prompt()
    m.click(X + 200, 36, 2)
    time.sleep(0.5)

    # the clock and the calendar
    m.click(1024 - 40, 12)
    for _ in range(30):
        out = vm.run("cat /windows/Calendar/month/contents")
        if re.search(r"\w+ 20\d\d", out):
            break
        time.sleep(0.3)
    now = vm.run("python -c \"import time; print(time.strftime('%B %Y|%A|%Y-%m-|') + str(time.localtime()[2]))\"")
    month, weekday, prefix, day = re.search(r"\n(\w+ \d+\|\w+\|[\d-]+\|\d+)", now).group(1).split("|")
    check("calendar: a click on the clock opens this month", month in out, out)
    time.sleep(1)
    out = vm.run("grep '' /windows/Calendar/about/contents")
    check("calendar: today", f"{weekday} {day} " in out, out)
    x0, y0 = 1024 - 330 - 12 + 1, 32 + 24
    vm.run("mkdir -p /home/calendar")
    first = next(i for i in range(7) if re.search(r"\n1\*?planpi", vm.run(f"cat /windows/Calendar/day{i}/contents")))
    cell = first + 14                                           # the 15th
    m.click(x0 + 8 + cell % 7 * 45 + 20, y0 + 64 + cell // 7 * 28 + 12)
    time.sleep(1)
    m.click(x0 + 100, y0 + 300)
    vm.keys(*"dentist")
    time.sleep(1.5)
    out = vm.run(f"cat /home/calendar/{prefix}15")
    check("calendar: a note is a file", "dentist" in out, out)
    check("calendar: and the day shows it", "15*" in vm.run(f"cat /windows/Calendar/day{cell}/contents"))
    m.pixels()
    m.click(x0 + 226, y0 + 20)
    time.sleep(1.5)
    out = vm.run("cat /windows/Calendar/month/contents") + vm.run("cat /windows/Calendar/notes/contents")
    check("calendar: the next month", month not in out and "dentist" not in out, out)
    m.click(x0 + 24, y0 + 20)
    time.sleep(1.5)
    out = vm.run("cat /windows/Calendar/notes/contents")
    check("calendar: and back, with the note", "dentist" in out, out)
    m.click(x0 + 100, y0 + 300)
    vm.keys("ctrl-a", "backspace")
    time.sleep(1)
    check("calendar: without a note there is no file", "15" not in vm.run("ls /home/calendar"), vm.run("ls /home/calendar"))
    m.click(1024 - 40, 12)
    time.sleep(1.5)
    check("calendar: the clock closes it again", "Calendar" not in vm.run("ls /windows"))

    # back to the text screen
    vm.keys("f12")
    time.sleep(1)
    out = vm.run("/info.py")
    check("terminal: 80 x 24 on the text screen", "size (80, 24) 80" in out, out)
    vm.run("desktop")
    time.sleep(2)
    out = vm.run("/info.py")
    check("terminal: and as the window again afterwards", "size (100, 30) 100" in out, out)
    check("terminal: the system is fine", "Traceback" not in vm.run("ps") and "desktop.py" in vm.run("ps"))


if __name__ == "__main__":
    terminal(sys.argv[1])
