"""/proc, and term9: a terminal that is a text, and programs that open inside it."""
import os, re, shutil, sys, time

from smoke import VM, check
from desktop import Mouse

KEYS = {" ": "spc", "/": "slash", ".": "dot", "-": "minus", "&": "shift-7", "(": "shift-9", ")": "shift-0", "+": "shift-equal",
        ":": "shift-semicolon", "\n": "ret", "\t": "tab", "|": "shift-backslash"}


def term9(kernel):
    vm = VM(kernel, "128M")
    try:
        proc(vm)
        use(vm)
    except BaseException:
        if "SHOTS" in os.environ:
            Mouse(vm).pixels()
            shutil.copy(vm.tmp.name + "/screen.ppm", os.environ["SHOTS"] + "/term9.ppm")
        raise
    finally:
        vm.close()


def out(vm, command):
    return vm.run(command).replace("\r", "").split("\n", 1)[1].rsplit("planpi:", 1)[0]


def proc(vm):
    vm.put("/count.py", "import time, sys\nn = 0\nwhile 1:\n    try:\n        n += 1\n        open('/n', 'w').write(str(n))\n        time.sleep(0.1)\n"
                        "    except KeyboardInterrupt:\n        open('/n', 'w').write('interrupted')\n        sys.exit()\n")
    pid = re.search(r"pid (\d+)", vm.run("/count.py a 'b c' &"))[1]
    folder = "/proc/" + pid
    files = out(vm, "ls " + folder)
    check("proc: a folder for a program", all(name in files for name in "status args folder parent space limits windows terminal ctl".split()), files)
    text = out(vm, f"cat {folder}/status")
    check("proc: status", re.match(r"name: count.py\nstate: \w+\ncpu: \d+\.\d\d\nrunning: \d+\.\d\d\nmemory: \d{5,}\nmode: user\nrights: usual\n$", text), text)
    check("proc: args", out(vm, f"cat {folder}/args") == "/count.py a 'b c'\n", out(vm, f"cat {folder}/args"))
    check("proc: folder and parent", out(vm, f"cat {folder}/folder {folder}/parent") == "/\n4\n")
    vm.run(f"write {folder}/ctl stop")
    time.sleep(0.3)
    first = out(vm, "cat /n")
    time.sleep(0.6)
    check("proc: stop", first == out(vm, "cat /n") and "state: stopped" in out(vm, f"cat {folder}/status"), first)
    vm.run(f"write {folder}/ctl start")
    time.sleep(0.6)
    check("proc: start", first != out(vm, "cat /n"), first)
    for command, answer in ((f"write {folder}/ctl dance", "write failed"), (f"write {folder}/status x", "write failed"), (f"rm {folder}", "cannot remove"),
                            ("rm /proc", "cannot remove"), ("mkdir /proc/x", "cannot create"), ("write /proc/x y", "write failed"),
                            ("write /proc/4/ctl kill", "write failed"), ("write /proc/0/ctl stop", "write failed"), ("mv /proc /elsewhere", "mv:"),
                            (f"mv {folder} /elsewhere", "mv:"), ("python -c \"open('/proc/0/ctl', 'w').write('kill')\"", "PermissionError")):
        text = out(vm, command)
        check("proc: not possible: " + command[:40], answer in text, text)
    vm.run(f"write {folder}/ctl interrupt")
    time.sleep(1.5)
    check("proc: interrupt", out(vm, "cat /n") == "interrupted" and pid + "/" not in out(vm, "ls /proc"), out(vm, "ls /proc"))
    pid = re.search(r"pid (\d+)", vm.run("/count.py &"))[1]
    vm.run(f"echo kill > /proc/{pid}/ctl")
    check("proc: kill", pid + "/" not in out(vm, "ls /proc") and "count.py" not in vm.run("ps"))
    # what a limited program sees of it
    vm.put("/limited.py", "import os\ndef t(f, *a):\n    try: return f(*a)\n    except OSError as e: return type(e).__name__\nme = '/proc/' + str(os.getpid())\n"
           "print('own', t(lambda: open(me + '/args').read()), t(lambda: open(me + '/limits').read()))\nprint('others', t(os.listdir, '/proc'), t(lambda: open('/proc/4/status').read()), t(lambda: open('/proc/4/ctl', 'w').write('kill')))\n"
           "print('itself', t(lambda: open(me + '/ctl', 'w').write('kill')), t(lambda: open('/proc/1/args').read()))\n")
    vm.run("write /limits/limited.py read: / ")
    text = vm.run("/limited.py").replace("\r", "")
    check("proc: a limited program sees itself", "own /limited.py\n read: /\nnetwork: no\n" in text, text)
    check("proc: and nobody else", "others PermissionError PermissionError PermissionError\nitself PermissionError PermissionError\n" in text, text)
    vm.put("/home/spaces/bad", "/x: /proc\neverything else: hidden\nlimits: yes\n")
    text = vm.run("space bad /count.py")
    check("proc: not through a space either", "mistake" in text, text)
    # nothing of it on the disk, and nothing is lost
    used = lambda: int(re.search(r"heap: +(\d+)", vm.run("mem"))[1])
    vm.run("cat /proc/4/status | cat")
    before = used()
    for _ in range(20):
        vm.run("cat /proc/4/status | cat")
    check("proc: no memory is lost", used() - before < 3000, f"{before} {used()}")


class Terms:
    def __init__(self, vm):
        self.vm, self.m = vm, Mouse(vm)

    def type(self, text):
        for char in text:
            self.key(KEYS.get(char, char))

    def key(self, name):
        self.m.command("sendkey " + name, 0.09)

    def text(self, name="term9"):
        return out(self.vm, f"cat '/windows/{name}/text.txt'")

    def shows(self, what, pattern, name="term9"):
        for _ in range(25):
            text = self.text(name)
            if re.search(pattern, text, re.S):
                break
            time.sleep(0.3)
        check("term9: " + what, re.search(pattern, text, re.S), text[-1500:])

    def until(self, what, command, pattern):
        for _ in range(25):
            text = out(self.vm, command)
            if re.search(pattern, text, re.S):
                break
            time.sleep(0.3)
        check("term9: " + what, re.search(pattern, text, re.S), text)

    def rows(self):
        return out(self.vm, "cat /windows/term9/text/contents").split("\n\n", 1)[1].split("\n")

    def click(self, word, button=4, last=False):
        rows = self.rows()
        at = [i for i, row in enumerate(rows) if word in row]
        row = at[-1 if last else 0]
        self.m.move(75 + 4 + (rows[row].index(word) + len(word) // 2) * 8 + 2, 110 + 4 + row * 16 + 8)
        self.m.command(f"mouse_button {button}")
        self.m.command("mouse_button 0")
        time.sleep(0.6)


def use(vm):
    vm.run("mkdir /home/documents")
    vm.put("/home/documents/bad.py", "def f(x):\n    return 1 / x\n\nprint('hello', input('name? '))\nf(0)\n")
    vm.put("/home/documents/slow.py", "import time\nfor i in range(1000):\n    print('step', i)\n    time.sleep(0.3)\n")
    vm.run("desktop")
    time.sleep(2)
    t = Terms(vm)
    vm.run("/apps/term9.py /home/documents &")
    t.shows("starts with a prompt", "^/home/documents% $")

    # typing
    t.type("ls\n")
    t.shows("a command", r"^/home/documents% ls\n +\d+  bad.py\n +\d+  slow.py\n/home/documents% $")
    for _ in range(3):
        t.key("backspace")
    t.type("pwf")
    t.key("backspace")
    t.type("d\n")
    t.shows("Backspace leaves the prompt", r"/home/documents% pwd\n/home/documents\n/home/documents% $")
    t.type("python ba\t\n")
    t.shows("Tab; and a program that asks", r"python bad.py ?\nname\? $")
    t.type("ann\n")
    t.shows("gets its answer; and errors are shown", r"name\? ann\nhello ann\nTraceback.*line 2, in f\nZeroDivisionError.*\n/home/documents% $")
    t.key("up")
    t.key("up")
    t.key("home")
    t.type("echo ")
    t.key("ret")
    t.shows("Up and Home", r"% echo python bad.py ?\npython bad.py\n/home/documents% $")
    t.type("cd /lib\n")
    t.shows("has a folder of its own", "/lib% $")
    check("term9: the Terminal's stays", vm.run("pwd").replace("\r", "").endswith("\n/\nplanpi:/> "))
    t.type("cd /home/documents\n")

    # a program that goes on, while one types
    t.type("python slow.py\n")
    t.shows("output comes while it runs", "step 2\n")
    t.type("abc")
    time.sleep(1.5)
    t.shows("what is typed stays behind it", r"step \d+\nabc$")
    t.key("ctrl-c")
    t.shows("Ctrl-C", r"% $")
    check("term9: it has ended", "slow.py" not in vm.run("ps"))
    t.type("cat\nx\n")
    t.shows("a program that reads lines", r"% cat\nx\nx\n$")
    t.key("ctrl-d")
    t.shows("Ctrl-D is the end for it", r"x\nx\n/home/documents% $")
    t.type("python\n1+1\n")
    t.shows("Python, line by line", r">>> 1\+1\n2\n>>> $")
    t.key("ctrl-c")
    t.type("2+3\n")
    t.shows("Ctrl-C doesn't end it", r">>> 2\+3\n5\n>>> $")
    t.key("ctrl-d")
    t.shows("Ctrl-D does", r">>> (\n)?/home/documents% $")
    t.type("ls | sort | wc -l\n")
    t.shows("pipes", r"wc -l\n +2 *\n")

    # the text
    t.type("clear\n")
    t.shows("clear", "^/home/documents% $")
    vm.run("write /home/documents/note.txt see /welcome.txt and 2026-12-05")
    t.type("cat note.txt\n")
    t.shows("a file", "2026-12-05\n")
    t.click("/welcome.txt")
    t.until("the middle button opens", "ls /windows", "Editor/")
    vm.run("write /windows/Editor/events close")
    t.until("and it is gone", "ls /windows", "^(?!.*Editor)")
    vm.run("write /clipboard 'echo one")
    vm.run("python -c \"open('/clipboard', 'w').write('echo one' + chr(10) + 'echo two')\"")
    t.key("ctrl-v")
    time.sleep(1)
    t.shows("pasted lines wait", r"% echo one\necho two$")
    t.key("ret")
    t.shows("for Enter", r"echo one\necho two\none\n/home/documents% two\n/home/documents% $")
    vm.run("write /windows/term9/do uptime")
    t.shows("a file that runs a line", r"% uptime\nup .*seconds")

    # programs with windows
    t.type("calculator\n")
    t.until("a program", "ls /windows", "Calculator/")
    time.sleep(1)
    text = out(vm, "cat /windows/Calculator/contents")
    check("term9: is where the terminal was", "x: 74\n" in text and "y: 86\n" in text, text)
    pixel = t.m.pixels()[2]
    check("term9: and that one can't be seen", pixel(74 + 600, 86 + 350) != 0xFFFFFF, hex(pixel(674, 436)))
    pid = re.search(r"pid: (\d+)", text)[1]
    check("term9: /proc knows both", out(vm, f"cat /proc/{pid}/terminal /proc/{pid}/windows") == "/windows/term9\n/windows/Calculator\n", out(vm, f"cat /proc/{pid}/terminal /proc/{pid}/windows"))
    t.key("alt-f4")
    t.until("it ends", "ls /windows", "^(?!.*Calculator)")
    time.sleep(0.7)
    check("term9: and the text is back", t.m.pixels()[2](674, 436) == 0xFFFFFF)
    t.type("echo back\n")
    t.shows("with the keyboard", "echo back\nback\n")

    t.type("edit note.txt\n")
    t.until("the Editor inside", "cat /windows/Editor/contents", r"width: 656\nheight: 392.*file: /home/documents/note.txt")
    t.m.move(74 + 200, 86 + 12)
    t.m.command("mouse_button 1")
    t.m.move(74 + 260, 86 + 52)
    t.m.command("mouse_button 0")
    time.sleep(0.4)
    t.m.move(75 + 60 + 656 - 5, 110 + 40 + 392 - 5)
    t.m.command("mouse_button 1")
    t.m.move(75 + 60 + 656 - 5 - 80, 110 + 40 + 392 - 5 + 48)
    t.m.command("mouse_button 0")
    time.sleep(0.6)
    t.key("alt-f4")
    t.until("it is gone", "ls /windows", "^(?!.*Editor)")
    t.until("the terminal has its place and size now", "cat /windows/term9/contents", r"x: 134\ny: 126|y: 126\nx: 134|x: 134.*y: 126")
    text = out(vm, "cat /windows/term9/contents")
    check("term9: the size, too", "width: 576\n" in text and "height: 440\n" in text, text)
    vm.run("python -c \"import window; window.change('/windows/term9', x=74, y=86, width=656, height=392)\"")
    vm.run("write /windows/term9/events resize 656 392")
    time.sleep(0.5)

    t.type("browser\n")
    t.until("a limited program inside", "cat /windows/Browser/contents", r"x: 74.*|y: 86.*")
    time.sleep(1.5)
    text = out(vm, "cat /windows/Browser/contents")
    check("term9: in its size", "width: 656\n" in text and "height: 392\n" in text, text)
    t.key("ctrl-c")
    t.key("alt-f4")
    t.until("and ends", "ls /windows", "^(?!.*Browser)")
    t.shows("with the prompt again", r"% browser\n/home/documents% $")      # before that, keys may still go to the closing window
    t.type("calculator &\n")
    t.until("with & it has a window of its own", "ls /windows", "Calculator/")
    time.sleep(1)
    check("term9: elsewhere", "x: 74\n" not in out(vm, "cat /windows/Calculator/contents"), out(vm, "cat /windows/Calculator/contents"))
    t.shows("and the terminal goes on", r"started pid \d+\n/home/documents% $")

    # several, and the end
    vm.run("/apps/term9.py /lib &")
    t.until("one more", "ls /windows", "term9 2/")
    t.shows("with a folder of its own", "^/lib% $", "term9 2")
    vm.run("write '/windows/term9 2/do' cat")
    vm.run("write /windows/term9/do python slow.py")
    t.shows("both at the same time", "step 1\n")
    vm.run("write '/windows/term9 2/do' hello")
    t.shows("with programs of their own", "cat\nhello\nhello\n", "term9 2")
    vm.run("write /windows/term9/events close")
    t.until("closed", "ls /windows", r"^(?!.*term9/)")
    time.sleep(0.5)
    text = vm.run("ps")
    check("term9: its program ends with it, not what is in the background", "slow.py" not in text and "calculator.py" in text and "cat.py" in text, text)
    vm.run("write '/windows/term9 2/do' calculator")
    pid = re.search(r"pid: (\d+)", out(vm, "cat '/windows/term9 2/contents'"))[1]
    vm.run(f"kill {pid}")
    t.until("a terminal that is stopped goes away", "ls /windows", r"^(?!.*term9)")
    check("term9: the system is fine", "desktop.py" in vm.run("ps") and "Terminal/" in vm.run("ls /windows"))


if __name__ == "__main__":
    term9(sys.argv[1])
