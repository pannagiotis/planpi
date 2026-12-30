"""acme: files, folders and commands in panes, with the real mouse and keyboard."""
import os, re, shutil, sys, time

from smoke import VM, check
from desktop import Mouse

LEFT, MIDDLE, RIGHT = 1, 4, 2
KEYS = {" ": "spc", "/": "slash", ".": "dot", "-": "minus", "|": "shift-backslash", ">": "shift-dot", "<": "shift-comma", "\n": "ret"}


def acme(kernel):
    vm = VM(kernel, "128M")
    try:
        use(vm)
    except BaseException:
        if "SHOTS" in os.environ:
            Mouse(vm).pixels()
            shutil.copy(vm.tmp.name + "/screen.ppm", os.environ["SHOTS"] + "/acme.ppm")
        raise
    finally:
        vm.close()


class Acme:
    def __init__(self, vm):
        self.vm, self.m = vm, Mouse(vm)

    def out(self, command):
        return self.vm.run(command).replace("\r", "").split("\n", 1)[1].rsplit("planpi:", 1)[0]

    def contents(self, part=""):
        return self.out(f"cat '/windows/acme/{part}/contents'")

    def number(self, part, name):
        return int(re.search(rf"^{name}: (-?\d+)", self.contents(part), re.M)[1])

    def panes(self):
        """{name: number of the pane}"""
        found = {}
        for number in re.findall(r"folder  (\d+)/", self.out("ls /windows/acme")):
            bar = self.contents(number + "/bar").split("\n\n", 1)[1]
            found[bar.strip().split("  ")[0]] = number
        return found

    def pane(self, name, there=True):
        for _ in range(25):
            panes = self.panes()
            if (name in panes) == there:
                break
            time.sleep(0.3)
        check(f"acme: {name} is {'there' if there else 'gone'}", (name in panes) == there, str(panes))
        return panes.get(name)

    def rows(self, pane):
        return self.contents(pane + "/text").split("\n\n", 1)[1].split("\n")

    def body(self, pane, pattern, name):
        for _ in range(25):
            text = self.out(f"cat /windows/acme/{pane}/body")
            if re.search(pattern, text, re.S):
                break
            time.sleep(0.3)
        check("acme: " + name, re.search(pattern, text, re.S), text)
        return text

    def at(self, pane, x, y):
        x0, y0 = self.number("", "x") if "\nx:" in self.contents() else 40 + 34, self.number("", "y") if "\ny:" in self.contents() else 56 + 30
        return x0 + 1 + self.number(pane, "x") + x, y0 + 24 + self.number(pane, "y") + y

    def press(self, pane, x, y, button=LEFT):
        self.m.move(*self.at(pane, x, y))
        self.m.command(f"mouse_button {button}")
        self.m.command("mouse_button 0")
        time.sleep(0.7)

    def text(self, pane, word, button=LEFT):
        """Clicks a word that can be seen in the text."""
        rows = self.rows(pane)
        row = next(i for i, line in enumerate(rows) if word in line)
        self.press(pane, 4 + (rows[row].index(word) + len(word) // 2) * 8 + 2, 24 + 4 + row * 16 + 8, button)

    def bar(self, pane, word, button=MIDDLE):
        line = self.contents(pane + "/bar").split("\n\n", 1)[1]
        self.press(pane, 4 + (line.index(word) + len(word) // 2) * 8 + 2, 12, button)

    def top(self, word):
        self.press("bar", 4 + (self.contents("bar").split("\n\n", 1)[1].index(word) + 1) * 8, 12, MIDDLE)

    def type(self, text):
        for char in text:
            self.key(KEYS.get(char, char))

    def key(self, name):
        self.m.command("sendkey " + name, 0.09)

    def mark(self, pane, row, columns):
        """Marks characters of a row with the mouse."""
        y = 24 + 4 + row * 16 + 8
        self.m.move(*self.at(pane, 4 + columns[0] * 8, y))
        self.m.command("mouse_button 1")
        self.m.move(*self.at(pane, 4 + columns[1] * 8, y))
        self.m.command("mouse_button 0")
        time.sleep(0.4)

    def drag(self, pane, to):
        self.m.move(*self.at(pane, 10, 12))
        self.m.command("mouse_button 1")
        self.m.move(*to)
        self.m.command("mouse_button 0")
        time.sleep(0.8)


def until(a, command, pattern):
    for _ in range(25):
        if re.search(pattern, a.out(command), re.S):
            break
        time.sleep(0.3)


def use(vm):
    vm.run("mkdir /home/documents")
    vm.put("/home/documents/list.txt", "pear\napple\nfig\nsee other.txt:2 there\n")
    vm.put("/home/documents/other.txt", "first\nsecond\nthird\n")
    vm.put("/home/documents/bad.py", "def f(x):\n    return 1 / x\n\nprint('hello')\nf(0)\n")
    vm.put("/home/documents/slow.py", "import time\nfor i in range(1000):\n    print('step', i)\n    time.sleep(0.2)\n")
    vm.run("write '/home/documents/my notes.txt' a name with a space")
    vm.run("desktop")
    time.sleep(2)
    a = Acme(vm)
    vm.run("/apps/acme.py &")
    folder = a.pane("/home/documents/")
    guide = a.pane("+guide")
    a.body(folder, "^bad.py\nlist.txt\nmy notes.txt\nother.txt\nslow.py\n$", "a folder is shown")

    # opening
    a.text(folder, "list.txt", MIDDLE)
    file = a.pane("/home/documents/list.txt")
    a.body(file, "^pear\napple", "with its text")
    a.text(file, "other.txt:2", MIDDLE)
    other = a.pane("/home/documents/other.txt")
    check("acme: at the line", "cursor: 1 0" in a.contents(other + "/text"), a.contents(other + "/text"))
    a.text(folder, "notes", MIDDLE)
    spaces = a.pane("/home/documents/my notes.txt")
    a.bar(spaces, "Close")
    a.pane("/home/documents/my notes.txt", False)
    a.bar(guide, "Close")
    a.pane("+guide", False)
    a.text(folder, "list.txt", MIDDLE)
    check("acme: a file has one pane", len(a.panes()) == 3, str(a.panes()))

    # commands
    a.bar(other, "Close", LEFT)
    for _ in range(12):
        a.key("right")
    a.type("  python bad.py\n")
    output = a.pane("/home/documents/+output")
    a.body(output, r"\$ python bad.py\nhello\nTraceback.*line 2, in f\nZeroDivisionError", "a command at the top, with Enter; output and errors")
    a.text(output, "line 2", MIDDLE)
    bad = a.pane("/home/documents/bad.py")
    check("acme: the line of an error", "cursor: 1 0" in a.contents(bad + "/text"), a.contents(bad + "/text"))
    a.bar(other, "python")
    a.body(output, r"in f\n.*\$ python bad.py\nhello\n", "the same with a click, in the same pane")
    a.bar(bad, "Close")
    a.pane("/home/documents/bad.py", False)
    a.bar(output, "Clear")
    a.body(output, "^$", "Clear")
    a.bar(other, "Close")
    a.pane("/home/documents/other.txt", False)

    # writing, filters, saving
    a.text(file, "fig")
    a.key("end")
    a.type("\npwd")
    a.text(file, "pwd", MIDDLE)
    a.body(output, r"\$ pwd\n/home/documents\n", "a word in the text is a command")
    a.mark(file, 0, (0, 4))
    a.key("ctrl-a")
    a.bar(file, "Close", LEFT)
    a.key("end")
    a.type("  |sort  >wc -l")
    a.bar(file, "|sort")
    a.body(file, "^apple\nfig\npear\npwd\nsee other.txt:2 there\n?$", "a filter puts its result in place")
    a.text(file, "apple")
    a.bar(file, "Undo")
    a.body(file, "^pear\napple\nfig\npwd\nsee", "and that can be undone")
    a.bar(file, ">wc")
    a.body(output, r"\$ >wc -l\n +5", "a command that reads the text")
    check("acme: nothing is saved yet", "#2F4FA0" in a.contents(file + "/bar") and "pwd" not in a.out("cat /home/documents/list.txt"))
    a.bar(file, "Save")
    check("acme: Save", "#2F4FA0" not in a.contents(file + "/bar") and "fig\npwd\n" in a.out("cat /home/documents/list.txt"), a.out("cat /home/documents/list.txt"))
    a.text(file, "fig")
    a.type("x")
    a.key("ctrl-s")
    time.sleep(0.5)
    check("acme: Ctrl-S", "x" in a.out("cat /home/documents/list.txt").split("\n")[2], a.out("cat /home/documents/list.txt"))
    vm.run("write /home/documents/list.txt changed outside")
    a.body(file, "^changed outside\n$", "a file that another program changes")

    # Run several words that are marked
    a.text(file, "changed")
    a.key("ctrl-a")
    a.type("echo one   two")
    a.mark(file, 0, (0, 14))
    a.press(file, 4 + 6 * 8, 24 + 12, MIDDLE)
    a.body(output, r"\$ echo one   two\none   two\n", "marked words are one command")
    a.mark(file, 0, (0, 14))
    a.m.move(*a.at(file, 4 + 6 * 8, 24 + 12))
    a.m.command("mouse_button 2")
    a.m.command("mouse_button 0")
    time.sleep(0.5)
    x, y = a.m.at
    a.m.click(x + 20, y + 4 + 12)
    a.body(output, r"\$ echo one   two\n.*\$ echo one   two\none", "the right button's menu")

    # programs that go on
    vm.run("write '/windows/acme/%s/do' python slow.py" % folder)
    a.body(output, r"step 3\n", "output comes while a program runs")
    check("acme: it runs", "slow.py" in vm.run("ps"))
    a.bar(output, "Stop")
    time.sleep(1)
    check("acme: Stop", "slow.py" not in vm.run("ps"), vm.run("ps"))
    vm.run(f"write /windows/acme/{folder}/do poweroff")
    vm.run(f"write /windows/acme/{folder}/do python -c 'while 1: print(1234567890 ** 9)'")
    a.body(output, "it shows too much", "a program that never stops to print is stopped")
    vm.run(f"write /windows/acme/{folder}/do python -c 'print(input())'")
    a.body(output, "EOFError", "a program that asks gets no answer, and ends")

    # files of a pane
    vm.run(f"write /windows/acme/{file}/body from the shell")
    time.sleep(1)
    check("acme: a pane's text is a file", a.rows(file)[0] == "from the shell", str(a.rows(file)))
    vm.run(f"write /windows/acme/{file}/append and more")
    a.body(file, "from the shell\nand more", "append")
    vm.run("write /windows/acme/do /home/settings/acme")
    own = a.pane("/home/settings/acme")
    vm.run(f"write /windows/acme/{own}/tag /home/settings/acme  Close  Mine")
    time.sleep(1)
    check("acme: so is the line at the top", "Close  Mine" in a.contents(own + "/bar"), a.contents(own + "/bar"))

    # places
    before = a.number(own, "height")
    a.press(own, 10, 12)
    check("acme: a click on the square gives it room", a.number(own, "height") > before)
    right = a.number(output, "x")
    a.drag(own, a.at(folder, 150, 200))
    check("acme: a pane is moved to the other column", a.number(own, "x") == 0 < right and a.number(own, "y") > a.number(folder, "y"), a.contents(own))
    a.top("New column")
    columns = re.findall(r"folder  (column \d+)/", a.out("ls /windows/acme"))
    check("acme: New column", len(columns) == 3, str(columns))
    where = {c: a.number(c, "x") for c in columns}
    last = max(where, key=where.get)
    a.drag(last, (a.at(last, -60, 0)[0], a.at(last, 0, 40)[1]))
    check("acme: the width of a column", a.number(last, "x") < where[last] - 40, str(where))
    a.press(last, 4 + (3 + 5 + 3) * 8, 12, MIDDLE)
    check("acme: Close column", len(re.findall(r"folder  column", a.out("ls /windows/acme"))) == 2)
    a.m.click(74 + 1 + 900 - 30, 86 + 10)       # maximize
    time.sleep(1.5)
    wide = int(re.search(r"inside: (\d+)", a.contents())[1])
    check("acme: another size", sum(a.number(c, "width") for c in re.findall(r"folder  (column \d+)/", a.out("ls /windows/acme"))) in (wide, wide - 2), a.contents())
    a.m.click(1024 - 32, 28 + 10)
    time.sleep(1.5)

    # another name, and the end
    a.bar(file, "list.txt", LEFT)
    a.key("home")
    for _ in "/home/documents/list.txt":
        a.key("shift-right")
    a.type("new.txt")
    a.bar(file, "Save")
    check("acme: the name at the top is where it is saved", "from the shell" in a.out("cat /home/documents/new.txt"))
    a.pane("/home/documents/new.txt")
    a.body(folder, "new.txt", "and the folder shows it")
    a.press(file, 10, 12)
    a.text(file, "from")
    a.type("zz")
    vm.run("write /windows/acme/events close")
    until(a, "ls /windows", "acme 2/")
    check("acme: asks before it closes", "Save the changes" in a.out("cat '/windows/acme 2/a text/contents'"), a.out("ls /windows"))
    vm.run("write '/windows/acme 2/events' click Cancel")
    time.sleep(1)
    check("acme: and stays", "acme/" in a.out("ls /windows"))
    vm.run(f"write /windows/acme/{folder}/do python slow.py")
    time.sleep(1.5)
    vm.run("write /windows/acme/do Exit")
    until(a, "ls /windows", "acme 2/")
    vm.run("write '/windows/acme 2/events' click Don't save")
    until(a, "ls /windows", "^(?!.*acme)")
    time.sleep(1)
    out = vm.run("ps")
    check("acme: its commands end with it", "acme/" not in a.out("ls /windows") and "slow.py" not in out and "acme.py" not in out and "desktop.py" in out, out)


if __name__ == "__main__":
    acme(sys.argv[1])
