"""Spaces: programs for which names mean something else. In the shell, and with the window that makes them."""
import re, time

from smoke import VM, check

PROBE = r'''import os, sys, planpi
def t(f, *a):
    try: r = f(*a)
    except Exception as e: return type(e).__name__
    return r if r is None or isinstance(r, (str, int, list, bool)) else 'done'
def rd(p):
    with open(p) as f: return f.read()
def wr(p, m='w'):
    with open(p, m) as f: f.write('new')
for line in rd('/real/script').split('\n') if len(sys.argv) < 2 else sys.argv[1:]:
    print('=', line, '->', eval(line))
'''


def spaces(kernel):
    vm = VM(kernel)
    try:
        shell(vm)
    finally:
        vm.close()
    vm = VM(kernel)
    try:
        window(vm)
    finally:
        vm.close()


def shell(vm):
    for line in ("mkdir /real", "mkdir /real/sub", "mkdir /secret", "mkdir /secret/open", "mkdir /home/spaces", "mkdir /two", "write /real/a one",
                 "write /real/sub/b two", "write /secret/s hidden", "write /secret/open/o seen", "write /two/z zed"):
        vm.run(line)
    vm.put("/apps/probe.py", PROBE)

    def space(name, *lines):
        vm.put(f"/home/spaces/{name}", "\n".join(lines) + "\n")

    def ask(name, *tests, program="/apps/probe.py"):
        """{expression: result}, in this space"""
        out = {}
        for i in range(0, len(tests), 4):
            text = vm.run(f"space {name} {program} " + " ".join(f'"{t}"' for t in tests[i:i + 4])).replace("\r", "")
            for t in tests[i:i + 4]:
                found = re.search(r"^= " + re.escape(t) + r" -> (.*)$", text, re.M)
                out[t] = found[1] if found else text
        return out

    def expect(title, name, want, **more):
        got = ask(name, *want, **more)
        check("spaces: " + title, got == want, [(k, got[k], want[k]) for k in want if got[k] != want[k]])

    # ---- another place ----
    space("one", "# a comment", "/data: /real", "/deep/er/place: /two", "/look: /real read", "/secret: hidden", "/secret/open: /secret/open",
          "/file: /real/a", "/gone: /not/there")
    expect("a folder is really another one", "one", {
        "t(rd, '/data/a')": "one", "t(rd, '/data/sub/../sub/b')": "two", "sorted(os.listdir('/data'))": "['a', 'sub']",
        "t(wr, '/data/made')": "None", "t(rd, '/real/made')": "new", "t(rd, '/file')": "one", "planpi.space()": "one",
        "planpi.real('/data/sub/b')": "/real/sub/b", "planpi.real('/secret/s')": "None", "planpi.real('/welcome.txt')": "/welcome.txt"})
    check("spaces: and stays that way for others", "new" in vm.run("cat /real/made") and "data" not in vm.run("ls /").split())
    expect("places are listed", "one", {
        "[n in os.listdir('/') for n in ('data', 'deep', 'file', 'secret', 'gone', 'lib')]": "[True, True, True, True, False, True]",
        "os.listdir('/deep')": "['er']", "os.listdir('/deep/er')": "['place']", "os.listdir('/deep/er/place')": "['z']",
        "sorted(os.listdir('/')) == os.listdir('/')": "True", "os.path.isdir('/deep')": "True", "os.path.exists('/gone')": "False",
        "t(wr, '/deep/x')": "PermissionError", "planpi.changes('/deep') > 0": "True"})
    expect("hidden folders", "one", {
        "os.listdir('/secret')": "['open']", "t(rd, '/secret/s')": "FileNotFoundError", "t(rd, '/secret/open/o')": "seen",
        "t(wr, '/secret/s')": "PermissionError", "t(wr, '/secret/new')": "PermissionError", "t(os.remove, '/secret/s')": "PermissionError",
        "t(planpi.take, '/secret/s')": "PermissionError", "planpi.changes('/secret/s')": "0"})
    writes = {f"t({f}, {a})": "PermissionError" for f, a in (
        ("wr", "'/look/a'"), ("wr", "'/look/new'"), ("wr", "'/look/a', 'a'"), ("wr", "'/look/a', 'r+'"), ("os.remove", "'/look/a'"),
        ("os.mkdir", "'/look/m'"), ("os.rename", "'/look/a', '/data/c'"), ("os.rename", "'/data/a', '/look/c'"),
        ("planpi.replace", "'/look/a', None, 'x'"), ("planpi.append", "'/look/a', 'x'"), ("planpi.take", "'/look/a'"), ("os.rmdir", "'/look/sub'"))}
    expect("only reading", "one", dict(writes, **{"t(rd, '/look/a')": "one"}))
    expect("a place can't be removed or renamed", "one", {
        "t(os.rename, '/data', '/other')": "PermissionError", "t(os.rmdir, '/deep/er')": "PermissionError", "t(os.remove, '/file')": "PermissionError",
        "t(os.rename, '/data/sub', '/data/sub2')": "None", "t(os.rename, '/data/sub2', '/data/sub')": "None"})
    check("spaces: nothing was changed", "one" in vm.run("cat /real/a") and "hidden" in vm.run("cat /secret/s"))

    # ---- only some, or only reading ----
    space("few", "/lib: /lib read", "/d: /two", "everything else: hidden")
    expect("only what is listed", "few", {
        "os.listdir('/')": "['d', 'lib']", "t(rd, '/real/a')": "FileNotFoundError", "t(rd, '/d/../real/a')": "FileNotFoundError",
        "t(rd, '/home/spaces/few')": "FileNotFoundError", "t(wr, '/x')": "PermissionError", "t(wr, '/d/new')": "None",
        "len(rd(__file__)) > 100": "True", "t(wr, __file__)": "PermissionError", "t(os.chdir, '/real')": "FileNotFoundError",
        "__import__('fractions').Fraction(1, 2) + 1 == 1.5": "True", "os.getcwd()": "/"})
    vm.run("cd /real")
    expect("the current folder must be there", "few", {"os.getcwd()": "/"})
    expect("or it is kept", "one", {"os.getcwd()": "/real"})
    vm.run("cd /")
    expect("everything only for reading", "look-only", {
        "t(rd, '/real/a')": "one", "t(wr, '/real/a')": "PermissionError", "t(os.mkdir, '/m')": "PermissionError", "t(os.remove, '/home/settings')": "PermissionError"})
    space("other", "/apps: /two")
    expect("it can't change the real file behind its own name", "other", {
        "len(rd(__file__)) > 100": "True", "t(wr, __file__)": "PermissionError", "t(wr, '/apps/made')": "None", "t(rd, '/real/a')": "one"})
    check("spaces: so it is still there", "eval" in vm.run("cat /apps/probe.py"))

    # ---- what it starts, and getting out ----
    vm.put("/two/child.py", "import planpi, os; print('child in', planpi.space(), os.path.exists('/real'))")
    expect("what a program starts is in it too", "few", {"planpi.run('/d/child.py')": "0"})
    out = vm.run("space few /apps/probe.py \"planpi.run('/d/child.py')\"")
    check("spaces: and sees the same", "child in few False" in out, out)
    expect("no way out", "few", {"t(lambda: planpi.run('/d/child.py', space='one'))": "PermissionError", "t(lambda: planpi.spawn('/d/child.py', space='few'))": "PermissionError", "t(planpi.shell, 'pwd', '/', '/d/o')": "PermissionError",
                                 "t(planpi.run, '/apps/files.py')": "FileNotFoundError"})
    check("spaces: pipes", "ZED" in vm.run("space one cat /deep/er/place/z | tr a-z A-Z"))
    vm.put("/two/wait.py", "import planpi\ns = planpi.changes('/d')\nprint('waiting')\nprint('noticed', planpi.wait_change('/d', s, 10) != s)")
    vm.run("space few /two/wait.py > /noticed &")
    time.sleep(1)
    vm.run("write /two/z again")
    time.sleep(1)
    check("spaces: changes are noticed", "noticed True" in vm.run("cat /noticed"), vm.run("cat /noticed"))

    # ---- limited programs, in user mode ----
    vm.run("mkdir /evil")
    vm.run("mkdir /windows")
    vm.run("write /evil/e old")
    vm.put("/apps/evil.py", PROBE)
    vm.put("/limits/apps/evil.py", "read: /lib /evil /apps\nwrite: /evil\nown: /windows\n")
    space("evil", "/evil: /two", "/tools: /apps")
    expect("a limited program", "evil", {
        "t(rd, '/evil/z')": "again", "t(rd, '/evil/e')": "FileNotFoundError", "t(wr, '/evil/made2')": "None", "t(rd, '/real/a')": "PermissionError",
        "t(rd, '/two/z')": "PermissionError", "planpi.space()": "evil", "sorted(os.listdir('/evil'))[-1]": "z",
        "t(os.mkdir, '/windows/mine')": "None", "t(planpi.spawn, '/apps/evil.py')": "PermissionError", "t(planpi.shell, 'pwd', '/', '/d/o')": "PermissionError"}, program="/apps/evil.py")
    check("spaces: its files are in the other folder", "new" in vm.run("cat /two/made2") and "made2" not in vm.run("ls /evil"))
    space("evil2", "/evil: /two read", "/windows: /two")
    expect("what is only for reading, in user mode", "evil2", {
        "t(wr, '/evil/z')": "PermissionError", "t(wr, '/evil/n')": "PermissionError", "t(os.remove, '/evil/z')": "PermissionError",
        "t(planpi.replace, '/evil/z', None, 'x')": "PermissionError", "t(os.mkdir, '/evil/m')": "PermissionError", "t(rd, '/evil/z')": "again"}, program="/apps/evil.py")
    space("evil3", "/evil: /two", "/windows: /windows read", "everything else: hidden")
    expect("hidden and only for reading, in user mode", "evil3", {
        "t(os.mkdir, '/windows/mine2')": "PermissionError", "t(rd, '/evil/z')": "again", "len(rd(__file__)) > 100": "True"}, program="/apps/evil.py")
    vm.put("/two/start.py", "import planpi; planpi.run('/tools/evil.py', \"t(rd, '/real/a')\", \"t(rd, '/evil/z')\")")
    out = vm.run("space evil /two/start.py")
    check("spaces: another name doesn't free a program from its limits", "'/real/a') -> PermissionError" in out and "-> again" in out, out)

    # ---- limits that belong to a space: the program has none of its own ----
    vm.run("mkdir /windows/Other")
    vm.run("write /windows/Other/contents private")
    vm.run("write /clipboard copied")
    space("box", "/d: /two", "/look: /real read", "/lib: /lib read", "/windows: /windows", "everything else: hidden", "limits: yes")
    expect("limited: files", "box", {
        "t(rd, '/d/z')": "again", "t(wr, '/d/boxed')": "None", "t(rd, '/look/a')": "one", "t(wr, '/look/a')": "PermissionError", "t(wr, '/look/n')": "PermissionError",
        "t(rd, '/real/a')": "FileNotFoundError", "t(wr, '/real/a')": "PermissionError", "t(rd, '/clipboard')": "FileNotFoundError", "t(rd, '/home/spaces/box')": "FileNotFoundError",
        "t(wr, '/limits/apps/browser.py')": "PermissionError", "t(wr, '/apps/new.py')": "PermissionError", "len(rd(__file__)) > 100": "True", "t(wr, __file__)": "PermissionError",
        "sorted(os.listdir('/d'))[0]": "boxed", "t(os.remove, '/d/boxed')": "None", "t(os.mkdir, '/d/m')": "None", "t(os.rename, '/d/m', '/d/m2')": "None", "t(os.rmdir, '/d/m2')": "None"})
    expect("limited: only windows of its own", "box", {
        "t(rd, '/windows/Other/contents')": "PermissionError", "t(wr, '/windows/Other/events')": "PermissionError", "t(os.listdir, '/windows')": "PermissionError",
        "t(os.remove, '/windows/Other/contents')": "PermissionError", "[t(os.mkdir, '/windows/own'), t(wr, '/windows/own/contents'), t(rd, '/windows/own/contents')]": "[None, None, 'new']",
        "t(wr, '/windows/file')": "PermissionError"})
    net = "__import__('socket').create_connection(('{}', 80), 3)"
    expect("limited: nothing else", "box", {
        "t(planpi.spawn, '/d/start.py')": "PermissionError", "t(planpi.shell, 'pwd', '/', '/d/o')": "PermissionError", "t(planpi.kill, 1)": "PermissionError", "len(planpi.tasks())": "1", "t(__import__, '_screen') and t(__import__('_screen').open, 640, 480)": "PermissionError",
        "t(lambda: " + net.format("1.1.1.1") + ")": "PermissionError", "t(lambda: __import__('socket').getaddrinfo('example.com', 1) and 1)": "PermissionError"})
    vm.put("/two/ps.py", "import time; time.sleep(4)")
    vm.run("space box /two/ps.py &")
    time.sleep(0.7)
    check("spaces: limited: in user mode", re.search(r"user +ps.py", vm.run("ps")), vm.run("ps"))
    space("box2", "/d: /two", "/lib: /lib read", "everything else: hidden", "limits: yes", "network: internet")
    expect("limited: the internet, but not this home", "box2", {"t(lambda: " + net.format("10.0.2.2") + ")": "PermissionError", "t(lambda: " + net.format("192.168.1.1") + ")": "PermissionError"})
    space("box3", "/evil: /two", "/lib: /lib read", "/apps: /apps read", "/other: /real", "everything else: hidden", "limits: yes", "network: yes")
    expect("limited: a program with limits of its own keeps them", "box3", {
        "t(rd, '/evil/z')": "again", "t(rd, '/other/a')": "PermissionError", "t(wr, '/apps/x')": "PermissionError", "t(lambda: " + net.format("1.1.1.1") + ")": "PermissionError"}, program="/apps/evil.py")
    out = vm.run("space box")
    check("spaces: limited: the command says so", "are limited, without network" in out, out)
    vm.run("rm -r /windows/Other")
    hidden = "everything else: hidden\nlimits: yes\n"
    for i, lines in enumerate(("limits: yes", "everything else: read\nlimits: yes", "limits: maybe", "limits: yes\n" + hidden, "network: internet", "limits: no\nnetwork: yes",
                               hidden + "network: all", hidden + "/a: /", hidden + "/a: / read", hidden + "/w: /windows/Files", hidden + "/f: /far read", hidden + "/f: /far/bob", hidden + "/f: /far/bob/windows/x")):
        vm.put("/home/spaces/bad", lines + "\n")
        out = vm.run("python -c \"import planpi; planpi.run('/apps/probe.py', '1', space='bad')\"")
        check(f"spaces: limited: mistake {i + 1} is refused", "ValueError: mistake in line" in out and "= 1" not in out, out)
        out = vm.run("space bad")
        check(f"spaces: limited: mistake {i + 1} is explained", "space: " in out and "Traceback" not in out, out)

    # ---- mistakes ----
    for i, line in enumerate(("/a /b", "a: /b", "/a: b", "/: /real", "/a:", "/a: read", "everything else: gone", "/a: /b\n/a/../a: /c", "/a: hiden",
                              "/" + "x" * 300 + ": /real", "\n".join(f"/p{n}: /real" for n in range(25)))):
        vm.put("/home/spaces/bad", line + "\n")
        out = vm.run("python -c \"import planpi; planpi.run('/apps/probe.py', '1', space='bad')\"")
        check(f"spaces: mistake {i + 1} is refused", "ValueError: mistake in line" in out and "= 1" not in out, out)
        out = vm.run("space bad /apps/probe.py 1")
        check(f"spaces: mistake {i + 1} is explained", "= 1" not in out and "bad" in out and "Traceback" not in out, out)
    for name in "nothing", "../settings", "", ".":
        out = vm.run(f"python -c \"import planpi; planpi.run('/apps/probe.py', '1', space='{name}')\"")
        check(f"spaces: there is no space {name!r}", "FileNotFoundError" in out and "= 1" not in out, out)
    out = vm.run("space one")
    check("spaces: the command shows one", re.search(r"/look +is /real, only for reading\s", out) and re.search(r"/secret +is hidden\s", out) and "as usual" in out, out)

    free = lambda: int(re.search(r"(\d+) KiB free", vm.run("mem"))[1])
    vm.run("space one hello")
    before = free()
    for _ in range(12):
        vm.run("space one hello")
    check("spaces: they are freed", free() >= before - 64, (before, free()))


def window(vm):
    from desktop import Mouse
    vm.run("mkdir /real")
    vm.run("write /real/a one")
    vm.run("desktop")
    time.sleep(3)
    m = Mouse(vm)
    text = lambda path: vm.run(f"cat {path}").split("\n", 1)[1].rsplit("planpi:", 1)[0].replace("\r", "")

    def until(what, command, pattern):
        for _ in range(40):
            out = vm.run(command).replace("\r", "")
            if re.search(pattern, out, re.M):
                return check("spaces window: " + what, True)
            time.sleep(0.25)
        check("spaces window: " + what, False, out)

    def numbers(path):
        return {name: int(n) for name, n in re.findall(r"^(\w+): (-?\d+)$", text(f"'/windows/{path}/contents'"), re.M)}

    def corner(folder, part):
        """Where a part is on the screen, and its numbers. The desktop centers some windows."""
        w, p = numbers(folder), numbers(f"{folder}/{part}")
        x, y = w.get("x", (1024 - w["width"]) // 2), w.get("y", max(26, (768 - w["height"]) * 2 // 5))
        return x + 1 + p["x"] + (w["width"] if p["x"] < 0 else 0), y + 24 + p["y"], p

    def press(folder, part, times=1):
        """Clicks in the middle of a part."""
        x, y, p = corner(folder, part)
        m.click(x + p.get("width", 72) // 2, y + p.get("height", 24) // 2, times)

    def line(folder, part, row, times=1, head=0):
        x, y, p = corner(folder, part)
        m.click(x + 30, y + head + 4 + row * 18 + 9, times)

    def write(s):
        names = {"\n": "ret", "/": "slash", "-": "minus", " ": "spc", ".": "dot"}
        vm.keys(*(names.get(c, c) for c in s))

    vm.run("/apps/spaces.py &")
    until("opens with the space that Plan Π brings", "cat /windows/Spaces/places/contents", r"^/windows\t/windows\tcan change it$")
    time.sleep(1)
    press("Spaces", "new")
    until("asks for a name", "ls '/windows/New space'", "field")
    time.sleep(0.5)
    write("work\n")
    until("makes a space", "cat /home/spaces/work", "^everything else: as usual$")
    time.sleep(0.5)
    press("Spaces", "add")
    until("asks for a folder", "ls '/windows/A folder of the space'", "look")
    time.sleep(0.5)
    press("A folder of the space", "look")
    line("Choose a folder", "list", 0, 2)           # from /home up to /
    until("folders to choose from", "cat '/windows/Choose a folder/list/contents'", "^folder\treal$")
    time.sleep(0.5)
    rows = text("'/windows/Choose a folder/list/contents'").split("\n\n", 1)[1].split("\n")
    line("Choose a folder", "list", rows.index("folder\treal"))
    press("Choose a folder", "ok")
    until("the name is suggested", "cat '/windows/A folder of the space/name/contents'", r"\n\n/realplanpi")
    time.sleep(0.3)
    press("A folder of the space", "name", 2)
    vm.keys("ctrl-a")
    write("/data")
    press("A folder of the space", "how")
    until("only for reading", "cat '/windows/A folder of the space/how/contents'", "can only read")
    press("A folder of the space", "ok")
    until("the folder is in the space", "cat /home/spaces/work", "^/data: /real read$")
    time.sleep(0.5)
    line("Spaces", "places", 1, head=20)
    press("Spaces", "change")
    until("everything else", "ls /windows/Spaces*", "a text")
    time.sleep(0.5)
    press("Spaces 2", "Hidden")
    until("hidden, with what windows need", "cat /home/spaces/work", "^/windows: /windows\neverything else: hidden$")
    time.sleep(0.5)
    press("Spaces", "run")
    until("programs to choose from", "cat '/windows/Run in work/list/contents'", "^program\tfiles.py$")
    time.sleep(0.5)
    rows = text("'/windows/Run in work/list/contents'").split("\n\n", 1)[1].split("\n")
    line("Run in work", "list", rows.index("program\tfiles.py"), 2)
    until("the program runs in it", "cat /windows/Files/contents", "^space: work$")
    until("and sees only what it should", "cat /windows/Files/places/contents", "\n\nfolder\t/\nfolder\t/data\nfolder\t/home\nfolder\t/lib\nfolder\t/windowsplanpi")
    vm.keys("alt-f4")
    time.sleep(0.5)
    line("Spaces", "places", 5, head=20)
    press("Spaces", "change")
    until("limits", "ls '/windows/Spaces 2' /windows/Limits", "Internet")
    time.sleep(0.5)
    press("Limits", "Internet")
    until("limited programs", "cat /home/spaces/work", "^limits: yes\nnetwork: internet$")
    until("and the list says so", "cat /windows/Spaces/places/contents", "^Programs\tlimited, internet\t")

    # ---- the programs of Plan Π in a limited space ----
    vm.run("mkdir /home/shared")
    vm.run("write /home/shared/a.txt hello")
    vm.put("/home/spaces/guest", "/apps: /apps read\n/home/documents: /home/shared\n/lib: /lib read\n/home/pictures: /home/pictures read\n/home/settings: /home/settings read\n/windows: /windows\neverything else: hidden\nlimits: yes\n")
    for program, title in ("editor", "Editor"), ("writer", "Writer"), ("calculator", "Calculator"), ("paint", "Paint"), ("files", "Files"):
        vm.run(f"space guest /apps/{program}.py" + (" /home/documents/a.txt" if program == "editor" else "") + " &")
        until(f"{program} in a limited space", "ls /windows", f"^folder +.*{title}")
        time.sleep(1.5)
        out = vm.run("ps")
        check(f"spaces window: {program} runs in user mode", re.search(rf"user +{program}.py", out), out)
        if program == "editor":
            write("x")
            vm.keys("ctrl-s")
            time.sleep(1)
            check("spaces window: the editor saves in the shared folder", "xhello" in vm.run("cat /home/shared/a.txt"), vm.run("cat /home/shared/a.txt"))
        vm.keys("alt-f4")
        time.sleep(1)
        out = vm.run("ps")
        check(f"spaces window: {program} closes", f"{program}.py" not in out, out)
    vm.run("write /home/spaces/work /data /real")
    vm.run("/apps/spaces.py /apps/calculator.py &")
    until("a program can be brought along", "cat '/windows/Spaces 2/run/contents'", "Run calculator.py in it")


if __name__ == "__main__":
    import sys
    spaces(sys.argv[1])
