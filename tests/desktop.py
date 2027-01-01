"""The desktop, used with the mouse and keyboard through QEMU, and checked in the files."""
import os, re, sys, time

from smoke import VM, check


class Mouse:
    """Also knows what the screen looks like."""

    def __init__(self, vm):
        self.vm = vm
        self.at = 1100, 800
        self.move(0, 0)                         # stops in the corner, wherever it was

    def command(self, line, pause=0.06):
        self.vm.mon.sendall(line.encode() + b"\n")
        time.sleep(pause)

    def move(self, x, y):
        dx, dy = x - self.at[0], y - self.at[1]
        steps = max(abs(dx), abs(dy)) // 100 + 1            # QEMU holds back long moves
        for i in range(steps):
            self.command("mouse_move %d %d" % (dx * (i + 1) // steps - dx * i // steps,
                                               dy * (i + 1) // steps - dy * i // steps), 0.04)
        self.at = x, y

    def click(self, x, y, times=1):
        self.move(x, y)
        for _ in range(times):
            self.command("mouse_button 1")
            self.command("mouse_button 0")
        time.sleep(0.3)

    def drag(self, *points):
        self.move(*points[0])
        self.command("mouse_button 1")
        for p in points[1:]:
            self.move(*p)
        self.command("mouse_button 0")
        time.sleep(0.4)

    def pixels(self):
        path = os.path.join(self.vm.tmp.name, "screen.ppm")
        if os.path.exists(path):
            os.remove(path)
        self.command(f"screendump {path}", 0.5)
        data = open(path, "rb").read()
        width, height = map(int, data.split(b"\n", 3)[1].split())
        data = data[-width * height * 3:]
        return width, height, lambda x, y: int.from_bytes(data[(y * width + x) * 3:][:3], "big")


def desktop(kernel):
    vm = VM(kernel)
    try:
        use(vm)
    finally:
        vm.close()


def late_part(vm):
    """The window says which part has the keyboard before that part is there, as may happen from another machine."""
    vm.put("/late.py", """import os, time
from window import change
w = "/windows/Late"
def part(name, **p):
    os.mkdir(w + name)
    change(w + name, "", **p)
part("", title="Late", width=300, height=200, focus="name")
part("/a list", kind="list", x=8, y=8, width=80, height=80)
time.sleep(1)
part("/name", kind="field", x=8, y=100, width=200)
time.sleep(1)
""")
    vm.run("/late.py")
    vm.keys("o", "k")
    time.sleep(1)
    out = vm.run("cat /windows/Late/name/contents")
    check("desktop: a part that comes late gets the keyboard, if the window says so", out.replace("\r", "").split("\n\n")[-1].startswith("ok"), out)
    vm.run("python -c \"import shutil; shutil.rmtree('/windows/Late')\"")
    time.sleep(1)


def graphical_editor(vm, m, contents, until, start):
    def edits(title, keys, expected):
        """Checks what is in the file after these keys and Ctrl-S."""
        vm.keys(*keys, "ctrl-s")
        for _ in range(20):
            out = vm.run("cat /g.py").encode("latin1").decode("utf-8").replace("\r", "").split("\n", 1)[1]
            if out.startswith(expected + "planpi:"):
                break
            time.sleep(0.2)
        check("editor window: " + title, out.startswith(expected + "planpi:"), (out, expected))

    vm.put("/g.py", "def γειά():\n    return 'Привет'  # €\n")
    pid = start("/apps/editor.py /g.py", "Editor")
    vm.run("python -c \"import window; window.change('/windows/Editor', x=20, y=40)\"")
    time.sleep(0.6)
    page = contents("Editor/text", "return").encode("latin1").decode("utf-8")
    check("editor window: shows UTF-8 and line numbers", "  1  def γειά():\n  2      return 'Привет'  # €\n" in page, page)
    check("editor window: colors for Python", "0 5 8 #1F54C4" in page and "1 16 24 #1E7B34" in page and "1 26 29 #7C8590" in page, page)
    pixel = m.pixels()[2]
    left, top = 21 + 4 + 5 * 8, 40 + 24 + 38 + 4                  # the first character
    colors = {pixel(x, y) for x in range(left, left + 24) for y in range(top, top + 16)}
    check("editor window: they are on the screen", 0x1F54C4 in colors, colors)
    colors = {pixel(x, y) for x in range(left + 32, left + 40) for y in range(top, top + 16)}
    check("editor window: so is a Greek letter", 0x8A5A00 in colors, colors)
    first = "def γειά():\n    return 'Привет'  # €\n"
    edits("typing with the Greek layout", ("ctrl-end", "alt-shift", "l", "semicolon", "a", "alt-shift"), first + "λά")
    edits("new lines keep the indentation", ("shift-home", "backspace", "i", "f", "spc", "x", "shift-semicolon", "ret", "y"), first + "if x:\n    y")
    edits("undo", ["ctrl-z"] * 2, first + "if x:")
    edits("redo", ["ctrl-y"], first + "if x:\n    ")
    edits("cut and paste", ("shift-up", "shift-home", "ctrl-x", "ctrl-home", "ctrl-v"), "if x:\n    " + first)
    edits("Tab moves the selected lines", ("ctrl-a", "tab"), "    if x:\n        def γειά():\n        return 'Привет'  # €\n")
    edits("and Shift+Tab back", ("ctrl-a", "shift-tab"), "if x:\n    " + first)
    m.click(left + 8 * 9, top + 16 + 8, times=2)                  # the Greek name
    edits("a double click selects a word", ("f",), "if x:\n    " + first.replace("γειά", "f"))
    m.drag((left, top + 8), (left + 8 * 3, top + 8))
    edits("dragging selects", ("w", "h", "i", "l", "e", "spc"), "while x:\n    " + first.replace("γειά", "f"))
    vm.run("cp /g.py /h.py")
    vm.keys("ctrl-f")
    until("find asks", "ls /windows", "Find/")
    time.sleep(0.5)
    vm.keys("r", "e", "t", "u", "r", "n", "ret")
    until("and closes", "ls /windows", "^(?!.*Find)")
    edits("find", ("p", "a", "s", "s"), "while x:\n    " + first.replace("γειά", "f").replace("return", "pass"))
    vm.run("write /g.py other")
    vm.keys("ctrl-end", "z", "ctrl-s")
    until("a file that something else changed", "ls /windows", "Editor 2/")
    time.sleep(0.5)
    vm.keys("esc")
    time.sleep(0.5)
    check("editor window: isn't overwritten without asking", "other" in vm.run("cat /g.py"))
    m.click(20 + 660 + 2 - 12, 52)
    until("closing asks when there are changes", "ls /windows", "Editor 2/")
    time.sleep(0.5)
    vm.keys("esc")
    time.sleep(0.5)
    check("editor window: Esc stays", "Editor/" in vm.run("ls /windows"))
    vm.run("rm /windows/Editor")
    until("ends with its window", "ps", rf"^(?!.*\n *{pid} )")

    vm.run("python -c \"open('/tabs.txt', 'w').write('a\\tb\\r\\n' + 'if x\\r\\n' * 3000)\"")
    pid = start("/apps/editor.py /tabs.txt", "Editor")
    page = contents("Editor/text", "if x")
    check("editor window: tabs are wide, other files have no colors", "   1  a   b\n" in page and "#1F54C4" not in page, page)
    vm.keys("ctrl-end", "c", "ctrl-s")
    time.sleep(0.8)
    out = vm.run("python -c \"t = open('/tabs.txt').read(); print(t.count('\\r\\n'), repr(t[-4:]))\"")
    check("editor window: keeps \\r\\n", "3001 'x\\r\\nc'" in out, out)
    vm.run("python -c \"open('/bin.dat', 'wb').write(bytes(range(256)))\"")
    vm.run(f"kill {pid}")


def shortcuts(vm, m, contents, until, start):
    """Alt+Tab, Super+Shift+D and minimizing."""
    def order():
        """The names of all windows that aren't minimized."""
        time.sleep(0.4)
        out = vm.run("python -c \"import os, window; print('shown', *(n for n in sorted(os.listdir('/windows')) "
                     "if n[0] != '.' and 'minimized: yes' not in window.read('/windows/' + n)))\"")
        return re.search(r"\nshown ?(.*?)\r", out)[1]

    pid1 = start("/apps/calculator.py", "Calculator")
    pid2 = start("/apps/files.py /", "Files")
    vm.run("python -c \"import window; window.change('/windows/Calculator', x=20, y=40); window.change('/windows/Files', x=380, y=40)\"")
    time.sleep(0.5)
    pixel = m.pixels()[2]
    active = lambda x: pixel(x, 44) not in (0x8A93A0, 0x59616C)   # by the color of the title
    check("shortcuts: the new window is active", active(400) and not active(100))
    vm.keys("alt-tab")
    time.sleep(0.6)
    pixel = m.pixels()[2]
    check("shortcuts: Alt+Tab goes to the window before", active(100) and not active(400))
    vm.keys("alt-tab")
    time.sleep(0.6)
    pixel = m.pixels()[2]
    check("shortcuts: and back", active(400) and not active(100))
    vm.keys("alt-shift-tab")                                      # the last one: the terminal
    time.sleep(0.6)
    vm.keys("e", "c", "h", "o", "spc", "o", "k", "ret")
    check("shortcuts: Alt+Shift+Tab goes the other way", "ok\r\n" in vm.wait("ok\r\n", 5))
    vm.prompt()
    check("shortcuts: without changing the layout", "* us" in vm.run("layout"))

    vm.keys("meta_l-shift-d")
    check("shortcuts: Super+Shift+D minimizes everything", order() == "", order())
    pixel = m.pixels()[2]
    check("shortcuts: only the background is left", pixel(500, 500) != 0x101418 and pixel(500, 500) == pixel(5, 500), hex(pixel(500, 500)))
    vm.keys("a", "b", "ret")                                      # no window gets these
    vm.keys("alt-shift", "meta_l-shift-d", "alt-shift")                 # with the Greek layout
    check("shortcuts: Super+Shift+D again brings them back", order() == "Calculator Files Terminal", order())
    vm.keys("shift-3", "ret")
    check("shortcuts: in the same order", "#\r\n" in vm.prompt())
    m.click(20 + 230, 52)
    out = contents("Calculator")
    width = int(re.search(r"width: (\d+)", out)[1])
    small = 'resizable: no' in out
    m.click(20 + width + 2 - (32 if small else 52), 52)
    check("shortcuts: the minimize button", order() == "Files Terminal", order())
    m.click(100, 12)                                              # its name in the bar
    check("shortcuts: a click in the bar brings it back", order() == "Calculator Files Terminal", order())
    m.click(100, 12)
    check("shortcuts: and minimizes the active window", order() == "Files Terminal", order())
    vm.keys("alt-shift-tab")
    check("shortcuts: Alt+Tab reaches minimized windows", order() == "Calculator Files Terminal", order())
    vm.run("python -c \"import window; window.change('/windows/Files', minimized='yes')\"")
    check("shortcuts: minimized is a line in the file", order() == "Calculator Terminal" and "/apps" not in vm.run("ps"), order())
    full = 'title: Full\nwidth: 300\nheight: 200\nx: 60\ny: 80\n'
    vm.run("mkdir /windows/Full")
    vm.run(f"python -c \"open('/windows/Full/contents', 'w').write({full!r})\"")
    time.sleep(0.6)
    def large():
        """Whether the window fills the screen: what its inside looks like in two corners."""
        time.sleep(0.6)
        pixel = m.pixels()[2]
        return [pixel(x, y) == 0xF2F4F7 for x, y in ((5, 60), (1015, 700), (200, 200))]
    said = lambda: vm.run("cat /windows/Full/events")
    check("maximize: small at first", large() == [False, False, True])
    m.click(60 + 302 - 32, 92)
    check("maximize: the button", large() == [True, True, True] and "maximized: yes" in contents("Full") and "width: 300" in contents("Full"), contents("Full"))
    check("maximize: the program is told", "resize 1022 717" in said(), said())
    m.click(1024 - 32, 38)
    check("maximize: the button again", large() == [False, False, True] and "maximized" not in contents("Full"), contents("Full"))
    m.click(150, 92, 2)
    check("maximize: a double click on the title", large() == [True, True, True])
    m.click(150, 38, 2)
    check("maximize: and back", large() == [False, False, True])
    vm.keys("meta_l-f")
    check("maximize: Super+F", large() == [True, True, True])
    vm.keys("meta_l-f")
    check("maximize: Super+F again", large() == [False, False, True])
    vm.keys("meta_l-h")
    check("maximize: Super+H minimizes", "Full" not in order().split(), order())
    vm.run("rm -r /windows/Full")
    menu = lambda: (time.sleep(0.5), m.pixels()[2](3, 60) == 0x2A3340)[1]
    check("menu: closed", not menu())
    vm.keys("meta_l")
    check("menu: Super opens it", menu())
    vm.keys("meta_l")
    check("menu: and closes it", not menu())
    vm.keys("meta_l", "c", "ret")
    until("menu: Super, a letter and Enter start a program", "ls /windows", "Calculator 2/")
    vm.run("rm -r '/windows/Calculator 2'")

    vm.run(f"kill {pid2}")
    vm.run(f"kill {pid1}")
    until("back to the terminal", "ls /windows", r"^(?!.*(Calculator|Files))")
    m.click(600, 500)


def use(vm):

    def contents(name, wait=None):
        """A contents file, once it contains the text waited for."""
        for _ in range(30):
            out = vm.run(f"cat /windows/{name}/contents").replace("\r", "").partition("\n")[2]
            out = out[:out.rindex("planpi:")] + "\n"
            if wait is None or re.search(wait, out):
                break
            time.sleep(0.2)
        return out

    def until(title, command, pattern):
        for _ in range(30):
            out = vm.run(command)
            if re.search(pattern, out, re.S):
                break
            time.sleep(0.2)
        check("desktop: " + title, re.search(pattern, out, re.S), out)

    def start(line, folder):
        out = vm.run(line + " &")
        until("start " + line, "ls /windows", re.escape(folder) + "/")
        time.sleep(0.5)
        return int(re.search(r"pid (\d+)", out).group(1))

    # Text mode comes first and after, with the same characters on the screen.
    vm.run("desktop")
    until("starts with a terminal", "ls /windows", "Terminal/")
    time.sleep(1)
    m = Mouse(vm)
    width, height, pixel = m.pixels()
    check("desktop: graphics mode", (width, height) == (1024, 768), (width, height))
    check("desktop: the terminal is drawn", pixel(345, 720) == 0x101418, hex(pixel(345, 720)))
    m.click(600, 500)
    vm.keys("e", "c", "h", "o", "spc", "shift-h", "i", "ret")
    check("desktop: typing in the terminal", "Hi\r\n" in vm.wait("Hi\r\n", 5))
    vm.prompt()

    # A window made by hand
    vm.run("mkdir /windows/note")
    vm.run("write /windows/note/contents Hello from a folder")
    vm.run("python -c \"import window; window.change('/windows/note', x=100, y=100, width=200, height=80, background='red')\"")
    time.sleep(0.5)
    pixel = m.pixels()[2]
    check("desktop: mkdir and write make a window", pixel(290, 190) == 0xC83C3C, hex(pixel(290, 190)))
    m.drag((150, 110), (200, 200), (250, 160))
    check("desktop: dragging changes x and y", "x: 200\ny: 150\n" in contents("note"), contents("note"))
    m.drag((200 + 198, 150 + 24 + 77), (450, 300))
    check("desktop: dragging the corner changes the size", re.search(r"width: 25\d\nheight: 1[23]\d\n", contents("note")), contents("note"))
    m.click(200 + 252 - 12, 162)
    until("X deletes a window without a program", "ls /windows", r"^(?!.*note)")

    # Programs
    pid = start("/apps/calculator.py", "Calculator")
    vm.run("python -c \"import window; window.change('/windows/Calculator', x=20, y=40)\"")
    time.sleep(0.5)
    for col, row in (0, 0), (2, 1), (3, 1), (1, 1), (2, 3):       # 76 * 5 =
        m.click(20 + 1 + 8 + col * 46 + 20, 40 + 24 + 40 + row * 38 + 17)
    check("desktop: calculator with the mouse", contents("Calculator/display", "380").endswith("\n380\n"), contents("Calculator/display"))
    vm.keys("slash", "4", "ret")
    check("desktop: calculator with keys", "\n95\n" in contents("Calculator/display", "\n95\n"), contents("Calculator/display"))
    vm.run(f"kill {pid}")
    until("the window of a stopped program goes away", "ls /windows", r"^(?!.*Calculator)")

    pid = start("/apps/files.py /", "Files")
    vm.run("python -c \"import window; window.change('/windows/Files', x=20, y=40)\"")
    time.sleep(0.5)
    row = lambda i: (200, 40 + 24 + 72 + 22 + i * 18 + 9)
    m.click(*row(1), times=2)                                     # apps, bin, lib...
    check("desktop: files opens a folder", "/bin" in contents("Files/path", "/bin") and "desktop.py" in contents("Files/list", "desktop"), contents("Files/list"))
    vm.keys("down", "down")
    check("desktop: arrows in a list", "selected: 1\n" in contents("Files/list", "selected: 1\n"), contents("Files/list"))
    vm.run("write /bin/aaa.txt some text")            # which also sets the password "secret"
    check("desktop: files notices new files", "aaa.txt" in contents("Files/list", "aaa.txt"), contents("Files/list"))
    m.click(*row(1), times=2)
    until("files opens a text", "ls /windows", "Editor/")
    vm.run("python -c \"import window; window.change('/windows/Editor', x=360, y=30)\"")
    time.sleep(0.5)
    vm.keys("shift-1", "ret", "shift-a", "backspace", "b", "home", "delete", "c")
    m.click(360 + 1 + 120, 30 + 24 + 20)
    time.sleep(1)
    vm.keys(*"secret", "ret")                       # /bin is for the administrator
    until("the editor saves", "cat /bin/aaa.txt", "\n!\r?\ncsome text")
    m.click(360 + 660 + 2 - 12, 42)
    until("X asks a program to end", "ls /windows", r"^(?!.*Editor)")
    m.click(20 + 640 + 2 - 12, 52)
    until("the program has ended", "ps", rf"^(?!.*\n *{pid} )")

    pid = start("/apps/paint.py", "Paint")
    vm.run("python -c \"import window; window.change('/windows/Paint', x=20, y=40)\"")
    time.sleep(0.5)
    m.click(20 + 1 + 20, 40 + 24 + 8 + 30 + 13)                   # red
    m.drag((100, 100), (200, 150), (300, 100))
    time.sleep(1)
    pixel = m.pixels()[2]
    check("desktop: paint draws", pixel(150, 125) == 0xC83C3C and pixel(150, 170) == 0xFFFFFF, hex(pixel(150, 125)))
    m.click(20 + 460 + 2 - 12, 52)
    until("paint asks", "ls /windows", "Paint 2/")
    time.sleep(0.5)
    vm.run("python -c \"import planpi; planpi.append('/windows/Paint 2/events', 'click Don' + chr(39) + 't save' + chr(10))\"")
    until("paint closes", "ls /windows", r"^(?!.*Paint)")

    # The file manager's work
    vm.run("mkdir /w /w/zoo")
    for n in "one", "two", "three":
        vm.run(f"write /w/{n}.txt {n}")
    pid = start("/apps/files.py /w", "Files")
    vm.run("python -c \"import window; window.change('/windows/Files', x=20, y=40)\"")
    time.sleep(0.5)
    m.click(20 + 1 + 8 + 34 + 30, 40 + 24 + 20)
    until("New folder asks for the name", "ls /windows", "New folder/")
    time.sleep(0.5)
    vm.keys("d", "o", "c", "s", "ret")
    until("and creates it", "ls /w", "folder  docs/")
    time.sleep(0.5)
    vm.keys("t")                                                  # .., docs, zoo, one, three, two
    check("desktop: a letter finds a file", "selected: 4\n" in contents("Files/list", "selected: 4\n"), contents("Files/list"))
    m.click(*row(3))
    m.command("sendkey ctrl 1500")
    m.click(*row(5))
    time.sleep(3)                                                 # until QEMU lets go of Ctrl
    check("desktop: Ctrl+click selects one more", "selected: 3 5\n" in contents("Files/list", "selected: 3 5\n"), contents("Files/list"))
    vm.keys("ctrl-c")
    time.sleep(0.5)
    m.click(*row(1), times=2)
    time.sleep(0.5)
    vm.keys("ctrl-v")
    until("copy and paste", "ls /w/docs", "one.txt.*two.txt")
    time.sleep(0.5)
    vm.keys("ctrl-v")
    until("paste asks about files that exist", "ls /windows", r"Files 2/")
    time.sleep(0.5)
    vm.keys("ret")                                                # Replace
    time.sleep(1)
    vm.keys("esc")                                                # Skip the other
    time.sleep(1)
    vm.keys("home", "end", "ctrl-r")
    time.sleep(0.8)
    vm.keys("backspace", "backspace", "backspace", "backspace", "alt-shift", "f", "alt-shift", "ret")
    until("rename, with a Greek letter", "ls /w/docs", "two\xce\xc6|two\xcf\x86")
    time.sleep(0.5)
    vm.keys("shift-up", "ctrl-x", "backspace")
    time.sleep(0.8)
    vm.keys("ctrl-v")
    time.sleep(0.8)
    vm.keys("ret")                                                # one.txt exists: Replace
    until("cut and paste", "ls /w/docs", r"^(?!.*(one|two))")
    until("into the folder above", "ls /w", "two\xcf\x86")
    m.move(*row(3))
    m.command("mouse_button 2")
    m.command("mouse_button 0")
    time.sleep(0.4)
    m.click(row(3)[0] + 30, row(3)[1] + 4 + 9 * 24 + 12)          # Delete, in the menu
    until("the menu of the right button", "ls /windows", "Delete/")
    time.sleep(0.5)
    vm.keys("ret")
    until("delete", "ls /w", r"^(?!.*one.txt)")
    vm.run(f"kill {pid}")

    graphical_editor(vm, m, contents, until, start)
    late_part(vm)
    shortcuts(vm, m, contents, until, start)

    # Settings: a file, and a program that changes it
    vm.run("python -c \"import settings; settings.change('wallpaper', 'red'); settings.change('clock', '12')\"")
    time.sleep(1.5)
    check("desktop: the settings file sets the background", m.pixels()[2](5, 700) == 0xC83C3C)
    pid = start("/apps/Settings/general_settings.py", "General settings")
    vm.run("python -c \"import window; window.change('/windows/General settings', x=20, y=40)\"")
    time.sleep(0.8)
    m.click(21 + 16 + 44 + 10, 64 + 254 + 10)                     # the second color
    until("Settings changes the file", "cat /home/settings/general", "accent: #2E9E50")
    m.click(21 + 60, 64 + 36 + 2 + 7 * 18 + 9, times=2)           # de
    until("Settings adds a layout", "cat /home/settings/general", "keyboard: us gr de\r")
    m.click(1024 - 198, 12)                                    # the bar: "Sat 26 Dec  2:05 PM" is beside it
    until("the bar changes the layout", "layout", r"\* gr")
    vm.keys("alt-shift")
    until("so does Alt+Shift", "layout", r"\* de")
    vm.run("layout us")
    vm.run(f"kill {pid}")

    # A program that doesn't answer
    vm.put("/stuck.py", "from window import Window\nw = Window('Stuck', x=20, y=40, width=200, height=50)\nwhile True:\n    pass\n")
    pid = start("python /stuck.py", "Stuck")
    m.click(20 + 200 + 2 - 12, 52)
    until("X asks first", "ls /windows/Stuck", "events")
    m.click(20 + 200 + 2 - 12, 52)
    until("X again stops a stuck program", "ps", rf"^(?!.*\n *{pid} )")
    until("and its window", "ls /windows", r"^(?!.*Stuck)")

    # The menu
    m.click(20, 10)
    m.click(40, 26 + 4 + 2 * 24 + 12)                           # the third: Acme and Browser come first
    until("the menu starts programs", "ls /windows", "Calculator/")
    out = vm.run("ls /apps")
    row = out.count(".py") + 1                                  # Settings comes after the programs and Games
    m.click(20, 10)
    m.click(40, 26 + 4 + row * 24 + 12)
    m.move(200 + 40, 26 + 4 + row * 24 + 12)                    # into it, and then down
    m.click(200 + 40, 26 + 4 + (row + 1) * 24 + 12)
    until("a folder of programs is a menu beside it", "ls /windows", "Background/")
    vm.run("rm -r /windows/Background")
    vm.keys("meta_l", "s", "s", "s", "s", "s", "right", "g", "ret")  # snapshots, Spaces, SSH, stats, Settings
    until("and works with the keyboard", "ls /windows", "General settings/")
    vm.run("rm -r '/windows/General settings'")

    # Nonsense in the files must not stop the desktop.
    vm.put("/bad.py", r'''
import os, random
import planpi
random.seed(5)
kinds = "window box text button field list picture terminal page nonsense".split()
values = "0 -1 5 99999999999999999999 -99999 1.5 x #12345 #12345g #ffffff red yes".split() + ["", "\x00", "é", "0x10", "yes", "3 4", "0 0 5 red, 0 3 9 blue, 1 2 3 x, -1 5 2 #ffffff, 0 9 999999999 red", "5 1 9", "0 1 99999999999"]
keys = "x y width height color background border text align selected secret file title resizable pid kind minimized maximized styles scrolls top focus inks shades cursor scroll".split()
os.mkdir("/windows/bad")
for i in range(150):
  try:
    path = "/windows/bad" + "/p%d" % (i % 9) * (i % 4)
    os.makedirs(path, exist_ok=True)
    text = "".join("%s: %s\n" % (random.choice(keys), random.choice(values)) for _ in range(random.randrange(9)))
    if i % 4:
        text += "kind: " + random.choice(kinds) + "\n"
    data = (text + "\n" + "word é " * random.randrange(40) + "\n" * random.randrange(5)).encode()
    if i % 10 == 9:
        data = bytes(random.randrange(256) for _ in range(300))
    with open(path + "/contents", "wb") as f:
        f.write(data)
    for bad in b"", b"P6", b"P6 9999 9999 255\n", b"P6 100 100 255\nxx", b"P6 0 5 255\n", b"P6\n#" + b"x" * 400:
        if i % 13 == 1:
            with open(path + "/picture.ppm", "wb") as f:
                f.write(bad)
            planpi.wait_change("/none", 0, 0.03)
    planpi.wait_change("/none", 0, 0.03)
  except FileNotFoundError:
    pass                         # it had the pid of no program, so the desktop deleted it
import shutil
shutil.rmtree("/windows/bad", ignore_errors=True)
print("survived")
''')
    out = vm.run("python /bad.py")
    check("desktop: nonsense in contents files", "survived" in out, out)
    until("still running", "ps", "desktop")
    m.click(600, 500)

    # Back to text and to graphics again; the windows are still there, and no memory is lost.
    vm.keys("f12")
    time.sleep(0.5)
    check("desktop: F12 returns to text", m.pixels()[:2] == (720, 400))
    vm.keys("meta_l-d", "e", "c", "h", "o", "spc", "7", "ret")
    check("desktop: Super means nothing in text mode", "\necho 7\r\n7\r\n" in "\n" + vm.prompt().replace("\r\r", "\r"))
    vm.run("echo in text mode")
    check("desktop: the text screen is intact", any("in text mode" in vm.text(r) for r in range(1, 25)), vm.text(24))
    until("no desktop left", "ps", r"^(?!.*desktop)")
    def used():
        time.sleep(0.3)
        return int(re.search(r"heap: +(\d+)", vm.run("mem")).group(1))
    before = used()
    for _ in range(5):
        vm.run("desktop")
        time.sleep(1)
        vm.keys("f12")
    check("desktop: leaves no memory behind", used() == before, (before, used()))
    vm.run("desktop")
    time.sleep(2)
    m = Mouse(vm)
    check("desktop: starts again", m.pixels()[:2] == (1024, 768))
    until("the windows are still there", "ls /windows", "Calculator/.*Terminal/")
    out = vm.run("desktop") + vm.run("echo x")
    time.sleep(1)
    check("desktop: only one", m.pixels()[:2] == (1024, 768))
    vm.send("crash")
    vm.wait("KERNEL PANIC", 10)
    time.sleep(0.5)
    check("desktop: a kernel panic is readable", m.pixels()[:2] == (720, 400) and any("PANIC" in vm.text(r) for r in range(1, 25)))


if __name__ == "__main__":
    desktop(sys.argv[1] if len(sys.argv) > 1 else "build/planpi.elf")
