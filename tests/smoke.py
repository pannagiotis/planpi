"""Boots Plan Π headless in QEMU and drives its shell over the serial port."""
import math, os, re, select, socket, subprocess, sys, tempfile, time

QEMU = os.environ.get("QEMU", "qemu-system-i386")


class VM:
    # The tests keep their own files at the top, so programs may change that here; what belongs to the system stays closed.
    EVERYONE = "write: / /home /ftp/files /windows /clipboard /tmp /far /net\nread: /bin /apps /lib /limits /ftp /machines /.system /welcome.txt\n"

    def __init__(self, kernel, mem="64M", disk=None, extra=(), usual=False, start=None):
        """usual: with the rights and the folder that Plan Π starts with. start: it counts down as for a person, and this is typed then."""
        self.tmp = tempfile.TemporaryDirectory()
        path = os.path.join(self.tmp.name, "mon")
        self.p = subprocess.Popen(
            [QEMU, "-cpu", "qemu32,+rdrand,+smep,+smap,+umip,+ssse3,+sse4.1,+aes,+pclmulqdq", "-kernel", kernel, "-m", mem, "-display", "none", "-serial", "stdio",
             "-monitor", f"unix:{path},server,nowait"]
            + (["-drive", f"file={disk},format=raw,if=ide,index=0"] if disk else []) + ([] if start is not None else ["-append", "console" if usual else "admin"]) + list(extra),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.buf = ""
        self.boot = ""
        if start:
            self.boot = self.wait("Enter: at once.")
            self.type(start)
        self.boot += self.prompt()
        self.mon = socket.socket(socket.AF_UNIX)
        self.mon.connect(path)
        self.is_usual = usual or start is not None
        if not self.is_usual:
            self.open_up()

    def open_up(self):
        if "administrator" in self.boot:
            self.put("/limits/everyone", self.EVERYONE)
            self.run("exit")
        self.run("cd /")

    def admin(self, line):
        """Does a line as the administrator, whose password is "secret"."""
        self.send("sudo " + line)
        self.give_password()
        return self.prompt()

    def give_password(self):
        while not (asked := re.search("New password for the administrator: |Administrator's password: ", self.buf)):
            if not select.select([self.p.stdout], [], [], 20)[0]:
                raise AssertionError(f"no question for the password; got {self.buf!r}")
            self.buf += os.read(self.p.stdout.fileno(), 65536).decode("latin1")
        self.buf = self.buf[asked.end():]
        self.send("secret")
        if asked[0][0] == "N":
            self.wait("again: ")
            self.send("secret")

    def wait(self, text, timeout=20):
        """Returns output up to and including text."""
        end = time.time() + timeout
        looked = 0                              # there is nothing in what came before this: megabytes are possible
        while self.buf.find(text, looked) < 0:
            looked = max(0, len(self.buf) - len(text))
            if not select.select([self.p.stdout], [], [], max(0, end - time.time()))[0]:
                raise AssertionError(f"timed out waiting for {text!r}; got {self.buf!r}")
            data = os.read(self.p.stdout.fileno(), 65536)
            if not data:
                raise AssertionError(f"QEMU exited; got {self.buf!r}")
            self.buf += data.decode("latin1")
        out, self.buf = self.buf.split(text, 1)
        return out + text

    def prompt(self):
        out = self.wait("planpi:")
        self.shown = self.wait("> ")
        return out + self.shown

    def send(self, line):
        self.p.stdin.write(line.encode() + b"\r")
        self.p.stdin.flush()

    def type(self, text):
        self.p.stdin.write(text.encode())
        self.p.stdin.flush()

    def put(self, name, source):
        """Creates a Python program; the shell's write command only takes one line."""
        self.run(f"write {name} {source}" if "\n" not in source else f"write {name} x")
        if "\n" in source:
            if re.match("/(limits|lib|bin|apps|machines|ftp)/", name) and "administrator" not in getattr(self, "shown", ""):
                self.send("sudo python")
                self.give_password()
            else:
                self.send("python")
            self.wait(">>> ")
            self.type(f"f = open({name!r}, 'w')\r")
            self.wait(">>> ")
            for i in range(0, len(source), 500):      # a line has at most 1023 characters
                self.type(f"_ = f.write({ascii(source[i:i + 500])})\r")
                self.wait(">>> ")
            self.type("f.close()\r")
            self.wait(">>> ")
            self.type("\x04")
            self.prompt()

    SYSTEM = re.compile(r"(write|rm|mkdir|cp|mv) (.* )?/(limits|lib|bin|apps|machines|ftp(?!/files))\b[^ ]*( [^/]*)?$|write /(limits|lib|bin|apps|machines|ftp)/|.*>>? ?/(limits|lib|bin|apps|machines|ftp(?!/files))/|machine (moves|add|remove|allow|stats) |ftp (on|allow|address|user|remove|tls)\b|/passive.py")

    def run(self, line):
        if not getattr(self, "is_usual", True) and "administrator" not in self.shown and self.SYSTEM.match(line):        # preparing a test
            return line + "\r\n" + self.admin(line)
        if line.split(" ")[0] == "desktop":     # the notice of the first start has a test of its own
            self.send("write /home/settings/notice read")
            self.prompt()
        if line == "desktop":                   # most tests type in the Terminal, which isn't shown by itself
            self.send(self.TERMINAL)
            self.prompt()
        self.send(line)
        return self.prompt()

    TERMINAL = ("python -c \"import os, window; p = '/windows/Terminal'; os.path.exists(p) or (os.makedirs(p + '/console'), "
                "window.change(p, x=340, y=330, width=640, height=384), window.change(p + '/console', kind='terminal', x=0, y=0, width=0, height=0))\"")

    def keys(self, *names):
        for n in names:
            self.mon.sendall(f"sendkey {n} 20\n".encode())
            time.sleep(0.1)

    def screen(self):
        """The VGA text screen: 25 rows of (character, attribute)."""
        self.mon.settimeout(0.3)
        try:
            while self.mon.recv(65536):         # discard earlier output
                pass
        except TimeoutError:
            pass
        self.mon.settimeout(10)
        self.mon.sendall(b"xp /2000hx 0xb8000\n")
        out = b""
        # The monitor echoes the command, so only look after the first address of the answer.
        while len(cells := re.findall(rb" 0x([0-9a-f]{4})\b", out.partition(b"b8000:")[2])) < 2000:
            out += self.mon.recv(65536)
        cells = [(chr(int(c[2:], 16)), int(c[:2], 16)) for c in cells]
        return [cells[i:i + 80] for i in range(0, 2000, 80)]

    def text(self, row):
        return "".join(c for c, _ in self.screen()[row]).rstrip()

    def close(self):
        self.p.kill()
        self.p.wait()
        self.mon.close()
        self.tmp.cleanup()


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name)
    if not ok:
        sys.exit(f"output was: {detail!r}")


def expect(vm, cmd, pattern):
    out = vm.run(cmd)
    check(cmd, re.search(pattern, out, re.S), out)
    return out


def console(vm):
    """History, Tab and moving in the line."""
    UP, DOWN, RIGHT, LEFT, HOME, END, DELETE = "\033[A", "\033[B", "\033[C", "\033[D", "\033[H", "\033[F", "\033[3~"

    def rows():
        """The text of the screen from the last prompt on."""
        time.sleep(0.3)
        lines = ["".join(c for c, _ in r).rstrip() for r in vm.screen()[1:]]
        last = max(i for i, r in enumerate(lines) if r.startswith("planpi:"))
        return lines[last:]

    def line(title, keys, expected):
        vm.type(keys)
        shown = "".join(rows())
        check("console: " + title, shown == "planpi:/> " .rstrip() + (" " + expected if expected else ""), shown)
        vm.type("\x03")
        vm.prompt()

    def runs(title, keys, pattern):
        vm.type(keys + "\r")
        out = vm.prompt()
        check("console: " + title, re.search(pattern, out, re.S), out)

    vm.run("clear")
    vm.run("echo one"); vm.run("echo two"); vm.run("echo two"); vm.run("  ")
    line("Up", UP, "echo two")
    line("Up twice skips repeated and empty lines", UP * 2, "echo one")
    line("Down returns to the new line", "dra" + UP * 3 + DOWN * 3 + "ft", "draft")
    line("Down without a later line", "x" + DOWN, "x")
    runs("a recalled line can be changed", UP + "\x7f\x7f\x7fxyz", r"\necho xyz\r\n|\nxyz\r\n")
    line("the changed line is the newest", UP, "echo xyz")
    line("moving and inserting", "ac" + LEFT + "b" + HOME + "0" + END + "d" + LEFT * 2 + DELETE, "0abd")
    line("delete a word, to the end, to the start", "one two three" + "\x17" + LEFT * 4 + "\x0b" + LEFT + "\x15z", "z")
    long = "echo " + "".join(chr(97 + i % 26) for i in range(200))
    line("a line over several rows", long + HOME + "\033[1;5C" + "!" + END + "?", "echo!" + long[4:] + "?")
    line("deleting back over rows", long + "\x7f" * 198, long[:7])
    vm.run(long)
    line("recalling a long line, then a short one", UP + UP + DOWN + UP, "echo xyz")
    exact = "echo " + "x" * (80 - 9 - 5)
    line("a line that just fills the row", exact + LEFT + "y" + END + "z", exact[:-1] + "yxz")

    line("Tab completes a command", "upt\t", "uptime")
    line("Tab completes a program", "gue\t.", "guess .")
    line("Tab completes a file", "cat wel\t.", "cat welcome.txt .")
    line("Tab completes folders and files in them", "cat /lib\tra\t.", "cat /lib/random.py .")
    line("Tab as far as names agree", "cat /lib/te\tm\t.", "cat /lib/tempfile.py .")
    line("Tab without a match", "cat zzz\t\t", "cat zzz")
    line("Tab in the middle", "cat wel /lib" + LEFT * 5 + "\t", "cat welcome.txt  /lib")
    line("cd only offers folders", "cd we\t\t", "cd we")          # there is welcome.txt
    line("python only offers programs", "python wel\t", "python wel")
    vm.run("clear")
    vm.type("cat /lib/te\t\t")
    out = rows()
    vm.type("\x03")
    vm.prompt()
    vm.prompt()
    text = [("".join(c for c, _ in r)).rstrip() for r in vm.screen()[1:5]]
    check("console: Tab twice lists", text[0] == "planpi:/> cat /lib/te" and text[1].split() == ["tempfile.py", "terminals.py", "textwrap.py"]
          and out[0] == "planpi:/> cat /lib/te", (text, out))
    runs("history", "history", r"   27  echo two\r\n.*echo xyz\r\n")

    vm.run("clear")
    vm.keys("u", "p", "t", "tab", "ret", "up", "up", "left", "delete")
    check("console: keyboard", rows()[0] == "planpi:/> clea", rows())
    vm.type("\x03")
    vm.prompt()

    vm.send("python")
    vm.wait(">>> ")
    vm.type("a = input('? ')\r")
    vm.wait("\n? ")
    vm.type("ello" + HOME + "h" + END + "!" + UP + "\t\r")
    vm.wait(">>> ")
    vm.type("a\r")
    check("input() can be edited", "'hello!'" in vm.wait(">>> "))
    vm.type("impo\tplanp\t\r")
    vm.wait(">>> ")
    vm.type("planpi.geti\x7f\t()\r")
    out = vm.wait(">>> ")
    check("prompt: Tab", re.search(r"\n\d+\r\n", out), out)
    vm.type("\x04")
    vm.prompt()


def editor(vm):
    """Drives /bin/edit.py with the PS/2 keyboard. Text starts on screen row 2."""
    def edit(name, *keys):
        vm.send("edit " + name)
        vm.wait("Cut line")
        vm.keys(*keys)

    def saved(name, content, title):
        vm.keys("ctrl-s", "ctrl-q")
        out = vm.prompt()
        out = vm.run("cat " + name).replace("\r", "")
        check("editor: " + title, out.split("\n", 1)[1].startswith(content + "planpi:"), out)

    edit("e.txt", *"abc", "ret", *"def", "ret", *"ghi")
    saved("e.txt", "abc\ndef\nghi", "type and save")
    edit("e.txt", "shift-right", "shift-right", "ctrl-c", "end", "ctrl-v")
    saved("e.txt", "abcab\ndef\nghi", "shift-right, copy, paste")
    edit("e.txt", "end", "shift-left", "shift-left", "ctrl-x", "down", "home", "ctrl-v")
    saved("e.txt", "abc\nabdef\nghi", "shift-left, cut, paste")
    edit("e.txt", "right", "shift-end", "ctrl-x", "down", "end", "shift-home", "ctrl-c", "down", "ctrl-v", "ctrl-v")
    saved("e.txt", "a\nabdef\nabdefabdefghi", "shift-end and shift-home")
    edit("e.txt", "down", "right", "shift-down", "ctrl-x", "up", "ctrl-v")
    saved("e.txt", "abdef\na\nabdefabdefghi", "shift-down, multi-line cut and paste")
    edit("e.txt", "down", "down", "shift-up", "shift-up", "x")
    saved("e.txt", "xabdefabdefghi", "shift-up, typing replaces selection")
    edit("e.txt", "ctrl-a", "delete", *"one", "ret", *"two", "ctrl-z", "ctrl-z", "ctrl-z", "ctrl-z", "ctrl-y", "ctrl-y")
    saved("e.txt", "one", "undo and redo")
    edit("e.txt", "end", "ret", *"two", "ret", *"one", "ctrl-g", "1", "ret", "end", "ctrl-f", *"one", "ret", "1", "backspace", "2", "home", "delete")
    saved("e.txt", "one\ntwo\n", "find, backspace, delete")

    edit("e.txt", *"zz", "ctrl-q", "ctrl-c")
    check("editor: quitting can be cancelled", "Cancelled" in vm.text(22), vm.text(22))
    vm.keys("ctrl-q", "n")
    vm.prompt()
    check("editor: discard changes", "zz" not in vm.run("cat e.txt"))
    edit("e.txt", "ctrl-o", "backspace", "slash", "x", "ret")
    check("editor: bad file name is not fatal", "Cannot write" in vm.text(22), vm.text(22))
    vm.keys("ctrl-backslash")
    out = vm.prompt()
    check("editor: Ctrl-\\ stops it", "stopped" in out, out)

    vm.put("h.py", 'def f(s: str): return len("a b") + 42 # note\n@deco\nx = None')
    edit("h.py", "shift-right", "shift-right")
    row = vm.screen()[2]
    line = "".join(c for c, _ in row)
    color = lambda word: row[line.index(word)][1]
    got = {w: color(w) for w in ("def", "f f(", "f(", "str", "return", "len", '"a', "42", "#")}
    check("Python highlighting", got == {"def": 0x1F, "f f(": 14, "f(": 15, "str": 11, "return": 14, "len": 11,
                                         '"a': 10, "42": 13, "#": 8}, got)
    vm.keys("ctrl-home", *["shift-apostrophe"] * 3)
    check("triple quotes recolor the following lines", all(a == 10 for row in vm.screen()[2:4] for c, a in row if c != " "))
    vm.keys("shift-apostrophe", "shift-apostrophe", "shift-apostrophe")
    check("closing the quotes restores them", vm.screen()[3][0][1] == 11 and vm.screen()[4][4][1] == 13)
    vm.keys("ctrl-q", "n")
    vm.prompt()
    edit("i.py", *"if", "spc", "x", "shift-semicolon", "ret", *"pass", "ret", "y")
    saved("i.py", "if x:\n    pass\n    y", "automatic indentation")

    # The same editor through a serial terminal's escape sequences.
    vm.send("edit e.txt")
    vm.wait("Cut line")
    vm.type("\x1b[1;2B\x18\x1b[F\x16!\x13\x11")
    vm.prompt()
    out = vm.run("cat e.txt")
    check("editor: serial terminal", "\ntwoone\r\n!" in out, out)

    vm.put("mk.py", 'with open("big.py", "w") as f:\n    for i in range(3000): f.write(f"    value{i} = {i}\\n")')
    vm.run("mk.py")
    t = time.time()
    edit("big.py", "ctrl-end")
    for _ in range(100):
        if "line 3001/3001" in (row := vm.text(1)):
            break
    check(f"editor: 3000-line file ({time.time() - t:.1f}s)", "line 3001/3001" in row, row)
    vm.keys("ctrl-a", "ctrl-c", "ctrl-v", "x", "ctrl-s", "ctrl-q")
    vm.prompt()
    out = vm.run("ls")
    size = sum(len(f"    value{i} = {i}\n") for i in range(3000)) + 1
    check("editor: large copy and paste", f"{size}  big.py" in out, out)
    for f in ("e.txt", "h.py", "i.py", "mk.py", "big.py", "clipboard"):
        vm.run("rm " + f)


def unicode(vm):
    """Characters beyond ASCII, and keyboard layouts."""
    def typed(title, keys, expected):
        vm.keys(*keys)
        time.sleep(0.2)
        vm.type("\r")
        out = vm.prompt().encode("latin1").decode("utf-8")
        check("unicode: " + title, expected in out, out)

    def greek(on=True):
        vm.keys("alt-shift")
        time.sleep(0.1)
        check("unicode: the layout in the status bar", vm.text(0).endswith("GR" if on else "US"), vm.text(0))

    echo = ("e", "c", "h", "o", "spc")
    vm.run("clear")
    vm.keys(*echo)
    greek()
    typed("Greek", ("shift-a", "b", "g", "w", "semicolon", "a", "spc", "shift-semicolon", "i", "semicolon", "shift-semicolon", "i"), "\nΑβγςά ϊΐ\r")
    greek(False)
    vm.keys(*echo)
    greek()
    typed("editing by characters", ("a", "b", "g", "d", "left", "left", "backspace", "delete", "home", "end", "e"), "\nαδε\r")
    vm.keys("caps_lock")
    greek(False)
    vm.keys(*echo)
    greek()
    vm.keys("a", "shift-a", "1")
    vm.keys("caps_lock", "ctrl-c")
    check("unicode: Caps Lock, and Ctrl-C in Greek", "ΑΑΑα1^C".replace("ΑΑ", "Α", 1)[-5:] in vm.prompt().encode("latin1").decode("utf-8").replace("ECHO ", ""))
    greek(False)

    def shows(line, expected):
        out = vm.run(line).encode("latin1").decode("utf-8")
        check("unicode: " + line, expected in out, out)

    vm.run("mkdir /ü")
    vm.run("write /ü/γειά.txt Привет, κόσμε €")
    shows("cat /ü/γ*", "\nПривет, κόσμε €\r")
    shows("cat /ü/γ\t", "\nПривет, κόσμε €\r")
    shows("cat /ü/γειά.txt | wc -m", "\n     16 \r")
    shows("ls /ü", "  γειά.txt")
    glyphs = "".join(chr(c) for c in list(range(0x3B1, 0x3CA)) + list(range(0x410, 0x450)) + list(range(0xC0, 0x100)))
    vm.run("clear")
    vm.run("echo " + glyphs)
    cells = [c for c, _ in vm.screen()[4]]
    check("unicode: each character has its own place in the font", len(set(cells[:60])) == 60, cells)
    vm.send("python")
    vm.wait(">>> ")
    vm.type("s = 'αβγ'\r")
    vm.wait(">>> ")
    vm.type("s.upper(), len(s), input()\r")
    vm.wait("\n")
    vm.type("ñandú\x7fü\r")
    out = vm.wait(">>> ").encode("latin1").decode("utf-8")
    check("unicode: at Python's prompt", "'ΑΒΓ', 3, 'ñandü'" in out, out)
    vm.type("\x04")
    vm.prompt()
    vm.send("edit /ü/x.txt")
    time.sleep(1)
    vm.type("Ω")
    time.sleep(0.3)
    row = vm.text(2)
    check("unicode: the editor shows it", row and row[0] not in "? ", row)
    vm.type("\x7f")
    vm.type("αβγ\033[D\x7f!\x13")
    time.sleep(0.5)
    vm.type("\x11")
    vm.prompt()
    shows("cat /ü/x.txt", "\nα!γ")
    # the shell's lines for a program, with all that they show in a file
    vm.put("/say.py", "import sys\nprint('out')\nprint('err', file=sys.stderr)\nprint(sys.stdin.read())\n1/0\n")
    vm.put("/lines.py", "import planpi\ndef r(line, folder='/', given=None):\n    after, pids = planpi.shell(line, folder, '/shown', given)\n    for p in pids: planpi.wait(p)\n"
           "    print('<' + line, after, len(pids), open('/shown').read().replace('\\n', '~') + '>')\n"
           "open('/given', 'w').write('b\\na\\n')\nr('pwd', '/bin')\nr('cd lib')\nr('sort', '/', '/given')\nr('cat /given | sort | wc -l')\nr('say.py | cat', '/', '/given')\nr('say.py > /only')\nr('nothing')\nr('poweroff')\n"
           "r('python -c \\'print(input())\\'')\n")
    out = vm.run("/lines.py")
    for want in ("<pwd /bin 0 /bin~>", "<cd lib /lib 0 >", "<sort / 1 a~b~>", "<cat /given | sort | wc -l / 2       2 ~>", "ZeroDivisionError: division by zero~out~b~a~~>",
                 "<say.py > /only / 1 err~Traceback", "<nothing / 0 unknown command 'nothing'", "<poweroff / 0 poweroff: only in the Terminal~>", "EOFError~>"):
        check("shell for programs: " + want[:40], want in out, out)
    vm.run("write /home/settings/general keyboard: xx de")
    time.sleep(1.2)
    check("unicode: settings with a wrong layout", vm.text(0).endswith("DE"), vm.text(0))
    vm.keys(*echo)
    typed("German, with a dead key and AltGr", ("semicolon", "y", "shift-minus", "equal", "e", "equal", "x", "alt_r-q", "spc"), "\nöz?é´x@")
    vm.run("rm /home/settings /lib/keyboards")
    time.sleep(1.2)
    typed("no settings and no layouts", ("e", "c", "h", "o", "spc", "z", "shift-2"), "\nz@\r")
    vm.run("rm /ü")


def main(kernel):
    vm = VM(kernel)
    try:
        expect(vm, "help", r"poweroff")
        expect(vm, "nonsense", r"unknown command 'nonsense'")
        expect(vm, "echo hexx\x7f\x7fllo world", r"\nhello world\r\n")
        expect(vm, "cat welcome.txt", r"Welcome to Plan .+!")
        vm.run("write note.txt first")
        vm.run("write note.txt second version")
        expect(vm, "cat note.txt", r"\nsecond version\r\n")
        expect(vm, "ls", r"15  note\.txt")
        vm.run("mkdir a"); vm.run("mkdir a/b"); vm.run("write a/b/f deep")
        expect(vm, "cd a/b", r"planpi:/a/b> ")
        expect(vm, "cat ../../a/b/f", r"\ndeep\r\n")
        vm.run("cd /"); vm.run("rm a")
        expect(vm, "ls a", r"no such file or folder")
        vm.run("rm note.txt")
        expect(vm, "cat note.txt", r"no such file")
        expect(vm, "memtest", r"memtest: ok")

        vm.keys("shift-e", "backspace", "e", "c", "h", "o", "spc", "shift-h", "i", "shift-1", "ret")
        out = vm.prompt()
        check("PS/2 keyboard", "\nHi!\r\n" in out, out)

        console(vm)

        def free():
            """Used heap, once the idle task has freed finished programs. (The kernel's heap keeps
            some pages for later use, so the number of free pages depends on what ran.)"""
            time.sleep(0.3)
            return re.search(r"heap:\s+(\d+)", vm.run("mem"))[1]

        def program(name, source, pattern, args="", answer=None):
            vm.put("t.py", source)
            vm.send("t.py " + args)
            if answer is not None:
                vm.type(answer)
            out = vm.prompt()
            check(name, re.search(pattern, out, re.S), out)

        vm.run("rm t.py")
        vm.run("hello")
        before = free()
        expect(vm, "hello Panos", r"Hello, Panos! It is \d\d:\d\d:\d\d\.")
        expect(vm, "primes 100000", r"\n9592 primes")
        expect(vm, "tree /", r"\n    bin/\r\n        cat\.py")
        check("finished programs are freed", free() == before, (free(), before))

        # Sizes that don't fit in 32 bits, and things too large for the stack.
        for name, title in ("limits.py", "impossible sizes are refused"), ("stack.py", "nothing large on the stack"):
            with open(os.path.join(os.path.dirname(__file__), name)) as f:
                vm.put(name, f.read())
            out = vm.run(name)
            check(title, re.search(r"\n(LIMITS|STACK) ok", out) and "False" not in out, out)
            vm.run("rm " + name)

        # The interactive prompt.
        vm.send("python")
        vm.wait(">>> ")
        def ask(line, pattern, until=">>> "):
            vm.type(line)
            out = vm.wait(until)
            check(f"prompt: {line!r}", re.search(pattern, out, re.S), out)
        ask("2**100\r", r"\n1267650600228229401496703205376\r")
        ask("for i in range(3):\r", r"", "... ")
        ask("print(i * 7)\r", r"", "... ")
        ask("\r", r"0\r\n7\r\n14\r")
        ask("1/0\r", r"ZeroDivisionError: division by zero")
        ask("\x1b[A\x1b[A\x1b[A\x1b[A\x1b[A\r", r"")
        ask("while True: pass\r\r", r"", "... ")
        time.sleep(0.5)
        ask("\x03", r"KeyboardInterrupt")
        ask("abc\x03", r"")
        vm.type("\x04")
        vm.prompt()
        check("prompt: Ctrl-D leaves", True)

        # Programs that misbehave.
        program("traceback", "def f():\n    return [][1]\nf()", r'File "/t\.py".*in f.*IndexError: list index out of range')
        program("syntax error", "x = = 1", r"SyntaxError")
        program("exit status", "import sys; sys.exit('bye')", r"\nbye")
        program("runaway recursion", "def f(): f()\nf()", r"RecursionError")
        program("runaway recursion in C", "a = []\nfor i in range(100000): a = [a]\nrepr(a)", r"RecursionError")
        program("memory limit", "a = [1]\nwhile True: a += a", r"MemoryError")
        # About one time in 30, the memory isn't free again at once (PYTHON.md, Limits).
        vm.put("/t.py", "a = []\ntry:\n    while True: a.append(bytes(9999))\nexcept MemoryError:\n"
               "    a = None\nprint('fine', len(bytes(1000000)))")
        outs = []
        while len(outs) < 3 and "\nfine 1000000" not in "".join(outs):
            outs.append(vm.run("t.py"))
        check("memory limit can be handled", "\nfine 1000000" in outs[-1], outs)
        program("missing file", "open('nope')", r"FileNotFoundError.*nope")
        program("kernel tasks cannot be killed", "import planpi; print(planpi.kill(0), planpi.kill(1), planpi.kill(2))",
                r"False False False")
        program("disk quota", "f = open('big', 'w')\ntry:\n    while True: f.write('x' * 100000)\nexcept OSError as e: print('full:', e)\n"
                "f.close()\nimport os; os.remove('big')", r"\nfull: ")
        out = vm.run("mem")
        check("a large file's memory is given back", int(re.search(r"used of (\d+)", out)[1]) < 2 << 20, out)
        program("input", "print('<' + input() + '>', __import__('sys').argv[1:])", r"<some text> \['a b', 'c'\]", "'a b' c", "some text\r")
        for name in ("uctypes", "machine"):
            program("no " + name, "import " + name, r"ImportError|ModuleNotFoundError")

        # One program's faults and memory use leave another one alone, and each keeps its own floats.
        vm.run("mkdir w")
        vm.put("w/good.py", "import sys, math\nk = float(sys.argv[1])\na = [0] * 5000\ns = 0.0\nfor r in range(60):\n"
               "    assert a == [r] * 5000\n    a = [x + 1 for x in a]\n    for i in range(500): s += math.sqrt(k + i) / 3\n"
               "open('/w/' + sys.argv[1], 'w').write(repr(s))")
        vm.put("bad.py", "a = [1]\nwhile True: a += a")
        for k in "123":
            vm.run(f"w/good.py {k} &")
        for _ in range(5):
            vm.run("bad.py")
        for _ in range(200):
            if "good.py" not in vm.run("ps"):
                break
            time.sleep(0.2)
        for k in 1, 2, 3:
            s = 0.0
            for r in range(60):
                for i in range(500):
                    s += math.sqrt(k + i) / 3
            out = vm.run(f"cat w/{k}")
            check(f"three programs beside a failing one: {k}", repr(s) in out, out)
        for f in ("w", "bad.py"):
            vm.run("rm " + f)
        vm.run("rm t.py")
        check("failed programs are freed", free() == before, (free(), before))

        editor(vm)
        check("editor is freed", free() == before, (free(), before))

        # CPU hogs must not stop the shell, and must share the CPU fairly.
        pids = [re.search(r"pid (\d+)", vm.run("spin &"))[1] for _ in range(3)]
        time.sleep(3)
        ps = vm.run("ps")
        cpu = [float(re.search(rf"\n\s*{p}\s+ready\s+([\d.]+)", ps)[1]) for p in pids]
        check(f"preemption (cpu seconds {cpu})", min(cpu) > 0.5 and max(cpu) < 1.5 * min(cpu), ps)
        for p in pids:
            vm.run(f"kill {p}")
        time.sleep(0.2)
        ps = vm.run("ps")
        check("kill", not re.search(r"(ready|running).*spin", ps), ps)
        check("killed programs are freed", free() == before)

        vm.send("spin")
        time.sleep(0.5)
        vm.keys("ctrl-c")
        out = vm.prompt()
        check("Ctrl-C", "KeyboardInterrupt" in out, out)
        vm.send("guess")
        vm.wait("Your guess: ")
        vm.type("\x03")
        out = vm.prompt()
        check("Ctrl-C while waiting for input", "KeyboardInterrupt" in out, out)
        for name, source in (("a loop that ignores Ctrl-C", "while True:\n    try:\n        while True: pass\n    except KeyboardInterrupt: pass"),
                             ("a long calculation", "x = 7 ** 300000 % 1\nwhile True: x = 7 ** 300000"),
                             ("a regex that backtracks", "import re; re.match('(a*)*b', 'a' * 40)"),
                             ("a sort", "while True: sorted(range(200000), key=lambda x: -x)")):
            vm.put("t.py", source)
            vm.send("t.py")
            time.sleep(0.7)
            vm.keys("ctrl-backslash")
            out = vm.prompt()
            check("Ctrl-\\ stops " + name, "stopped" in out, out)
        vm.run("rm t.py")
        check("stopped programs are freed", free() == before, (free(), before))
        pages = lambda: re.search(r"pages: (\d+)", vm.run("mem"))[1]
        before = pages()
        for _ in range(20):
            vm.run("hello")
        time.sleep(0.3)
        check("running programs costs no pages", pages() == before, (pages(), before))
        for _ in range(40):
            out = vm.run("spin &")
        check("task table or memory exhaustion", "cannot start program" in out or "MemoryError" in out, out)

        vm.send("reboot")
        vm.wait("Type 'help'")
        vm.prompt()
        check("reboot", True)
        vm.send("crash")
        out = vm.wait("(resolve with")
        check("null write panics", "page fault" in out and "write at address 00000004" in out, out)
    finally:
        vm.close()

    import disk
    from snapshots import snapshots
    snapshots(kernel)
    from snapwindow import snapwindow
    snapwindow(kernel)
    disk.main(kernel)
    from memory import memory
    memory(kernel)
    from commands import commands
    vm = VM(kernel)
    try:
        commands(vm)
        unicode(vm)
    finally:
        vm.close()
    from desktop import desktop
    desktop(kernel)
    from start import start
    start(kernel)
    from choosing import choosing
    choosing(kernel)
    from user import attack
    attack(kernel)
    from network import network
    network(kernel)
    from browser import browser
    browser(kernel)
    from terminal import terminal
    terminal(kernel)
    from plumber import plumber
    plumber(kernel)
    from admin import admin
    admin(kernel)
    from acme import acme
    acme(kernel)
    from term9 import term9
    term9(kernel)
    from rio import rio
    rio(kernel)
    from webcolors import webcolors
    webcolors(kernel)
    from desktops import desktops
    desktops(kernel)
    from faces import faces
    faces(kernel)
    from mail import mail
    mail(kernel)
    from games import games
    games(kernel)
    from stats import stats
    stats(kernel)
    from debugger import debugger
    debugger(kernel)
    from writer import writer
    writer(kernel)
    from scripts import scripts
    scripts(kernel)
    from frames import frames
    frames(kernel)
    from workers import workers
    workers(kernel)
    from spaces import spaces
    spaces(kernel)
    from ssh import ssh
    ssh(kernel)
    from pip import pip
    pip(kernel)
    from far import far
    far(kernel)
    from scp import scp
    scp(kernel)
    from machines import machines
    machines(kernel)
    from moving import moving
    moving(kernel)
    from ftp import after_a_restart, encrypted, ftp
    ftp(kernel)
    encrypted(kernel)
    from ftp_client import ftp_client
    ftp_client(kernel)
    after_a_restart(kernel)

    for mem in ("12M", "1G"):
        vm = VM(kernel, mem)
        try:
            out = vm.run("memtest")
            check(f"boot with {mem}", "memtest: ok" in out, out)
            expect(vm, "hello", "Hello, world")
            vm.put("/t.py", "f = open('/lib/fractions.py', 'r+'); old = f.read(); f.seek(3); f.write('Xy'); f.close()\n"
                   "new = open('/lib/fractions.py').read(); print(len(old) > 5000, new == old[:3] + 'Xy' + old[5:])\n"
                   "f = open('/lib/fractions.py', 'a'); f.write('end'); f.close(); print(open('/lib/fractions.py').read() == new + 'end')\n"
                   "f = open('/lib/fractions.py', 'w'); f.write(old); f.close(); print(open('/lib/fractions.py').read() == old)")
            out = vm.admin("/t.py")
            check(f"changes files that the kernel brought, with {mem}", out.count("True") == 4, out)
            out = vm.run("desktop")
            time.sleep(2)
            out += vm.run("ps") + vm.run("echo still here")
            check(f"desktop with {mem}", "\nstill here" in out and "PANIC" not in out and (mem == "12M" or "desktop" in out), out)
            vm.send("poweroff")
            check("poweroff", vm.p.wait(10) == 0)
        finally:
            vm.close()
    print("all passed")


if __name__ == "__main__":
    main(sys.argv[1])
