"""Two machines with Plan Π: programs on one with their windows on the other, and who is let in."""
import json, os, re, socket, sys, time

from desktop import Mouse
from ftp import free_ports
from smoke import VM, check

HELLO = r'''from window import Window
import planpi, os, time
w = Window("Hello", width=300, height=200, x=100, y=100)
w.add("text", "label", "Name?", x=8, y=8)
w.add("field", "name", x=8, y=40)
w.add("button", "ok", "OK", x=8, y=80, width=60)
w.add("list", "list", "one\ntwo\nthree", x=100, y=80, width=80, height=80)
for e in w.events():
    with open("/heard", "a") as f: f.write(repr(e) + "\n")
    if e.kind == "enter":
        w["label"].text = "Hello " + w["name"].text
        w["name"].text = ""
    if e.kind == "click":
        w.add("text", "more", "clicked", x=8, y=120)
with open("/heard", "a") as f: f.write("ended\n")
'''


class Two:
    """a runs the programs; b shows the windows."""

    def __init__(self, kernel):
        self.port = free_ports(2)
        self.a = VM(kernel, "128M", extra=("-nic", f"user,model=e1000,hostfwd=tcp:127.0.0.1:{self.port}-:5640"))
        self.b = VM(kernel, "128M", extra=("-nic", f"user,model=e1000,hostfwd=tcp:127.0.0.1:{self.port + 1}-:5640"))

    def close(self):
        self.a.close()
        self.b.close()


def until(title, vm, command, pattern, seconds=15):
    end = time.time() + seconds
    while True:
        out = vm.run(command)
        if re.search(pattern, out, re.S):
            check("machines: " + title, True)
            return out
        if time.time() > end:
            check("machines: " + title, False, out)
        time.sleep(0.3)


def machines(kernel):
    two = Two(kernel)
    try:
        use(two.a, two.b, two.port + 1)
    finally:
        two.close()


def reached(port):
    """What a stranger gets."""
    try:
        with socket.create_connection(("127.0.0.1", port), 5) as s:
            s.sendall(b"\x16\x03\x01\x00\x05hello")
            return s.recv(1000)
    except OSError:
        return b""


def use(a, b, port):
    def user(line):
        """What the user does, as the desktop would write it: a line of Python with W, the window's folder."""
        b.put("/do.py", "import planpi, os\nfrom window import change, read, parse\nW = '/windows/Hello'\n" + line + "\n")
        out = b.run("/do.py")
        check("machines: (the user acts)", "Traceback" not in out, out)

    # ---- who may ----
    check("machines: off at first", "linkd" not in b.run("ps") and "off" in b.run("machine"))
    key = re.search(r"[0-9A-Z]{5}(-[0-9A-Z]{5}){3}", b.run("machine key"))[0]
    wrong = re.search(r"[0-9A-Z]{5}(-[0-9A-Z]{5}){3}", b.run("machine key"))[0]
    out = b.run("machine add ann 10.0.2.2 short here")
    check("machines: a key that is too short", "20 letters" in out, out)
    b.run(f"machine add ann 10.0.2.77 {key} here")
    b.run("machine on")
    until("runs in user mode", b, "ps", r"user +linkd.py")
    time.sleep(3)                                   # until it listens
    check("machines: other addresses are cut off", reached(port) == b"")
    until("and written down", b, "cat /far/log", r"10\.0\.2\.2 refused: not the address")
    a.run(f"machine add bob 10.0.2.2:{port} {wrong.lower().replace('-', ' ').replace(' ', '')} there")
    a.put("/apps/hello.py", HELLO)
    out = a.run("machine run bob /apps/hello.py")
    check("machines: no program without connections", "machine on" in out, out)
    a.run("machine on")
    until("not with a wrong address", a, "machine", r"bob.*not connected: ")
    b.run("machine remove ann")
    b.run(f"machine add ann 10.0.2.2 {key} here")
    until("not with a wrong key", a, "machine", r"not connected: the key is not the same", 60)
    out = a.run("space on-bob /apps/hello.py")
    check("machines: a program says that there is no connection", "ConnectionError: there is no connection to bob" in out, out)
    a.run("machine remove bob")
    typed = key.lower().replace("0", "o").replace("1", "l")
    a.run(f"machine add bob 10.0.2.2:{port} {typed} there")
    until("connects with the right one", a, "machine", r"windows there: connected", 30)
    out = b.run("cat /far/log")
    check("machines: and that is written down", "ann: connected from 10.0.2.2" in out, out)
    b.run("machine remove ann")
    b.run(f"machine add ann 10.0.2.2:{port} {key} both")
    until("one that has its own port for the other says so", b, "machine", r"not connected: port \d+ there leads to this machine itself", 30)
    until("and still lets the other one in", a, "machine", r"windows there: connected", 60)
    time.sleep(12)
    out = a.run("machine") + b.run("cat /far/log")
    check("machines: and doesn't disturb it", "windows there: connected" in out and "connected again" not in out, out)
    b.run("machine remove ann")
    b.run(f"machine add ann 10.0.2.2 {key} here")
    time.sleep(2)
    until("connects again", a, "machine", r"windows there: connected", 60)
    out = a.run("cat /home/spaces/on-bob")
    check("machines: makes a space for it", "/windows: /far/bob/windows" in out, out)

    # ---- a window ----
    a.run("space on-bob /apps/hello.py &")
    out = until("the window is there", b, "cat /windows/Hello/contents", r"title: Hello.*machine: ann")
    check("machines: without what means something else here", "pid" not in out and "space" not in out, out)
    until("with its parts", b, "ls /windows/Hello", r"label.*list.*name.*ok")
    check("machines: and not on its own machine", "Hello" not in a.run("ls /windows"))
    user("change(W + '/name', 'Ann')\nplanpi.append(W + '/events', 'change name\\nenter name\\n')")
    until("the program hears of it and answers", b, "cat /windows/Hello/label/contents", "Hello Ann")
    until("and changes what was typed", b, "cat /windows/Hello/name/contents", r"kind: field\r\n[^A]*planpi")
    user("change(W, x=333, y=44)\nchange(W + '/list', selected=2)\nplanpi.append(W + '/events', 'select 2 list\\n')")
    until("the place of the window comes back", a, "cat /far/bob/windows/Hello/contents", r"x: 333")
    until("a selection, before the event", a, "cat /heard", r"select.*\[2\]")
    user("planpi.append(W + '/events', 'click ok\\n')")
    until("a new part", b, "cat /windows/Hello/more/contents", "clicked")

    # ---- both at once: they agree in the end ----
    a.put("/both.py", "from window import Window\nimport time\nw = Window('Both')\np = w.add('field', 'f', '0')\nfor i in range(60):\n"
          "    p.text = 'program %d' % i; p.set(color='#%06x' % i); w.poll(); time.sleep(0.05)\nfor e in w.events(): pass\n")
    a.run("space on-bob /both.py &")
    until("another window", b, "ls /windows", "Both")
    b.put("/both.py", "from window import change\nimport time\nfor i in range(60):\n    change('/windows/Both/f', 'user %d' % i, selected=i, color='#ff%04x' % i); time.sleep(0.04)\n")
    b.run("/both.py")
    time.sleep(3)
    mine, theirs = (vm.run(f"cat {at}/Both/f/contents").replace("\r", "").split("\n")[1:-1] for vm, at in ((a, "/far/bob/windows"), (b, "/windows")))
    check("machines: changes on both sides at once end the same", sorted(mine) == sorted(theirs) and "selected: 59" in mine, (mine, theirs))

    # ---- pictures ----
    a.put("/pic.py", "from window import Window\nimport os, time\nw = Window('Pic')\np = w.add('box', 'p').folder + '/picture.ppm'\n"
          "data = b'P6\\n300 200\\n255\\n' + bytes(i * 7 & 255 for i in range(180000))\n"
          "with open(p, 'wb') as f: f.write(data)\nw['p'].set(kind='picture')\nprint(sum(data), len(data))\n"
          "while not os.path.exists('/go'): time.sleep(0.1)\n"
          "with open(p, 'r+b') as f:\n    f.seek(100000); f.write(bytes(500))\nwith open(p, 'rb') as f: print(sum(f.read()))\nfor e in w.events(): pass\n")
    a.run("space on-bob /pic.py > /out &")
    b.put("/sum.py", "with open('/windows/Pic/p/picture.ppm', 'rb') as f: d = f.read()\nprint('is', sum(d), len(d))\n")
    until("a picture", b, "cat /windows/Pic/p/contents", "kind: picture")
    total = re.search(r"(\d+) 180015", a.run("cat /out"))[1]
    until("all of it", b, "/sum.py", f"is {total} 180015")
    a.run("touch /go")
    time.sleep(1)
    until("and what has changed in it", a, "cat /out", r"180015\r\n\d+")
    total = re.search(r"180015\r\n(\d+)", a.run("cat /out"))[1]
    until("on the other side, too", b, "/sum.py", f"is {total} 180015")

    # ---- the clipboard ----
    b.run("write /clipboard from bob")
    time.sleep(1.5)
    check("machines: the clipboard stays here", "from bob" not in a.run("cat /far/bob/clipboard"))
    user("planpi.append(W + '/events', 'key 22\\n')")
    until("until the user pastes there", a, "cat /far/bob/clipboard", "from bob")
    time.sleep(6)
    a.run("write /far/bob/clipboard sneaky")
    time.sleep(1.5)
    check("machines: a program can't change it by itself", "from bob" in b.run("cat /clipboard"))
    user("planpi.append(W + '/events', 'key 3\\n')")
    a.run("write /far/bob/clipboard copied")
    until("but when the user has just pressed a key", b, "cat /clipboard", "copied")

    # ---- the end of windows ----
    a.run("kill " + re.search(r"(\d+) +\S+ +\S*.*?both.py", [l for l in a.run("ps").split("\n") if "both.py" in l][0])[1])
    until("a window goes with its program", b, "ls /windows", r"^(?!.*Both).*Hello")
    b.run("rm /windows/Pic")
    until("a window that is deleted here ends its program", a, "ps", r"^(?!.*pic\.py)")
    a.put("/deaf.py", "from window import Window\nimport time\nw = Window('Deaf')\nwhile True: time.sleep(1)\n")
    a.run("space on-bob /deaf.py &")
    until("a program that doesn't listen", b, "ls /windows", "Deaf")
    for _ in range(2):
        b.put("/x.py", "import planpi\nplanpi.append('/windows/Deaf/events', 'close\\n')\n")
        b.run("/x.py")
        time.sleep(1)
    until("loses its window at the second try", b, "ls /windows", r"^(?!.*Deaf)")
    a.run("kill " + re.search(r"\d+", [l for l in a.run("ps").split("\n") if "deaf.py" in l][0])[0])

    started(a, b)
    stats(a, b)

    # ---- a connection that breaks ----
    b.run("machine off")
    until("without the connection, the window is gone", b, "ls /windows", r"^(?!.*Hello)")
    check("machines: its program goes on", "hello.py" in a.run("ps"))
    until("and knows it", a, "machine", "bob.*not connected")
    b.run("machine on")
    until("and the window comes back", b, "cat /windows/Hello/label/contents", "Hello Ann", 60)
    check("machines: where it was", "x: 333" in b.run("cat /windows/Hello/contents"))
    user("planpi.append(W + '/events', 'close\\n')")
    until("and closes", a, "cat /heard", "ended")
    until("on both", b, "ls /windows", r"^(?!.*Hello)")
    a.run("machine off")
    until("nothing is left", a, "ls /far", r"^(?!.*bob)")

    # ---- hostile ----
    hostile(a, b, key, port)

    # ---- with the desktops, as somebody would do it ----
    a.run("machine remove bob")
    a.run("rm /home/spaces/on-bob")
    a.run("desktop")
    b.run("desktop")
    m = Mouse(a)
    a.run("/apps/machines.py &")
    until("the window Machines", a, "ls /windows", "Machines")
    time.sleep(1)
    m.click(735, 118)                               # turn on
    until("turned on there", a, "ps", "linkd.py")
    time.sleep(2)
    m.click(262, 321)                               # add a machine
    until("asks for a machine", a, "ls /windows", "A machine")
    time.sleep(1)

    def types(text):
        for c in text:
            a.keys(c)
    x, y = (1024 - 500) // 2, (768 - 426) * 2 // 5 + 24
    types("bob")
    m.click(x + 470, y + 47)
    a.keys("ctrl-a")
    types(str(port))
    m.click(x + 100, y + 139)
    types(key.replace("-", "").lower())
    m.click(x + 200, y + 259)                       # windows there: yes
    m.click(x + 340, y + 398)                       # save
    time.sleep(1.5)
    a.keys(*"secret", "ret")                        # /machines is for the administrator
    until("which connects", a, "machine", "windows there: connected", 30)
    a.run("space on-bob /apps/editor.py &")
    text = "cat /windows/Editor/text/contents"
    until("the editor", b, text, "kind: page")
    time.sleep(1.5)
    waits = []
    for i in range(5):
        begun = time.time()
        b.keys("q")
        while "q" * (i + 1) not in b.run(text) and time.time() - begun < 10:
            pass
        waits.append(time.time() - begun)
    check("machines: typing", max(waits) < 3, waits)
    print("      a key is seen after %.2f s, there and back" % sorted(waits)[2])
    b.keys("ctrl-a", "ctrl-c")
    until("copies to the other machine", b, "cat /clipboard", "qqqqq")
    b.run("write /clipboard Pasted")
    b.keys("ctrl-v")
    until("and pastes from there", b, text, "Pasted")
    a.run("space on-bob /apps/pictures.py /home/pictures/Sea.jpg &")
    until("a picture of the other machine", b, "ls /windows/Sea.jpg/picture", "picture.ppm")
    b.keys("alt-f4")
    until("Alt+F4", b, "ls /windows", r"^(?!.*Sea).*Editor")
    until("ends the program there", a, "ps", r"^(?!.*pictures\.py)")
    # a program of a, started on b
    for line in a.run("ps").split("\n"):
        if "editor.py" in line:
            a.run("kill " + re.search(r"\d+", line)[0])
    until("the editor is gone", b, "ls /windows", r"^(?!.*Editor)")
    x, y = [int(re.search(rf"\b{k}: (\d+)", a.run("cat /windows/Machines/contents"))[1]) for k in "xy"]
    y += 24
    m.click(x + 60, y + 108)                        # bob
    m.click(x + 194, y + 228)                       # change
    until("its settings", a, "ls /windows", "folder +bob")
    time.sleep(1)
    left, top = [int(re.search(rf"\b{k}: (\d+)", a.run("cat /windows/bob/contents"))[1]) if re.search(rf"\b{k}: (\d+)", a.run("cat /windows/bob/contents")) else v for k, v in (("x", (1024 - 500) // 2), ("y", (768 - 426) * 2 // 5))]
    m.click(left + 200, top + 24 + 297)
    until("which programs it may start", a, "cat /windows/Programs/programs/contents", r"Calculator\tno.*Writer\tno")
    time.sleep(1)
    shot(m, "choose")
    listed = re.findall(r"^(\S.*)\t(?:yes|no)\r?$", a.run("cat /windows/Programs/programs/contents"), re.M)
    a.keys(*["down"] * listed.index("Editor"), "ret")
    until("one is chosen", a, "cat /windows/Programs/programs/contents", r"Editor\tyes")
    left2, top2 = (1024 - 420) // 2, (768 - 390) * 2 // 5
    time.sleep(0.5)
    m.click(left2 + 264, top2 + 24 + 360)
    time.sleep(0.5)
    shot(m, "chosen")
    until("and shown", a, "cat /windows/bob/starts/contents", "on this machine: Editor")
    shot(m, "bob")
    m.click(left + 200, top + 24 + 335)
    until("it may see the stats", a, "cat /windows/bob/stats/contents", "stats.: yes")
    m.click(left + 340, top + 24 + 398)
    time.sleep(1.5)
    a.keys(*"secret", "ret")
    until("saved", a, "cat /machines/bob", "may start: /apps/editor.py.*stats: yes")
    b.run("/apps/machines.py &")
    until("Machines on the other one", b, "ls /windows", "Machines")
    until("which knows it", b, "machine start ann", "editor", 30)
    time.sleep(1)
    n = Mouse(b)
    n.click(x + 60, y + 108)
    n.click(x + 504, y + 262)                       # run a program from there
    until("asks which program", b, "ls /windows", "Run from ann")
    time.sleep(1)
    shot(n, "from")
    b.keys("ret")
    until("the editor of the other machine", b, "cat /windows/Editor/contents", "machine: ann")
    time.sleep(1.5)
    b.keys("o", "k")
    until("types there", b, text, "ok")
    shot(n, "editor")
    b.keys("ctrl-s")
    until("asks for a name", b, "ls /windows", r"(?i)save|name")
    time.sleep(1)
    shot(n, "save")
    b.keys(*"note", "ret")
    until("and saves in the shared folder of that machine", a, "cat /home/shared/bob/note", "ok")
    check("machines: not here", "shared" not in b.run("ls /"))
    out = a.run("ps") + b.run("ps")
    check("machines: both still run", "PANIC" not in out and "linkd.py" in out, out)


def shot(mouse, name):
    """A picture of the screen, for whoever wants to look: SHOTS=folder."""
    if "SHOTS" in os.environ:
        from PIL import Image
        mouse.pixels()
        Image.open(os.path.join(mouse.vm.tmp.name, "screen.ppm")).save(f"{os.environ['SHOTS']}/{name}.png")


HOSTILE = r'''import socket, _tls, time, ujson, sys
import machine_files as m
who = m.Machine("x", key=KEY).secret()
def meet():
    s = socket.create_connection(("10.0.2.2", PORT)); t = _tls.meet(s, (who,), False)
    s.settimeout(0)
    for i in range(1000):
        if t.handshake(): break
        time.sleep(0.01)
    s.settimeout(8)
    return t
def send(t, what, data=b""):
    h = what if isinstance(what, bytes) else ujson.dumps(what).encode() + b"\n"
    t.sendall((len(h) + len(data)).to_bytes(4, "big") + h + data)
def cut(t):
    """whether the other side ends the connection"""
    try:
        end = time.time() + 8
        while time.time() < end:
            if not t.recv(5000): return True
    except OSError as e: return e.errno in (104, 32, 103, 9)
    return False
def new():
    t = meet(); send(t, {"do": "hello", "version": 1}); return t
def put(p, n=1, text=True, gone=[], **k): return {"do": "set", "path": p, "n": n, "set": k, "gone": gone, "text": text}
for name, what in TESTS:
    t = new()
    try:
        send(t, {"do": "folder", "path": "W"}); send(t, put("W", title="Bad"), b"")
        for x in what: send(t, *x) if isinstance(x, tuple) else send(t, x)
    except OSError: pass
    print("cut" if cut(t) else "OPEN", name); t.close(); time.sleep(0.3)
t = new()
send(t, {"do": "folder", "path": "Kind"}); send(t, put("Kind", title="Me", machine="you", pid="1", space="s"), b""); send(t, {"do": "folder", "path": "Kind/t"})
send(t, put("Kind/t", kind="terminal"), b""); send(t, put("Kind", n=2, gone=["machine"]), b"text"); send(t, {"do": "clip"}, b"stolen")
print("ready"); time.sleep(6); t.close()
'''


def started(a, b):
    """b starts programs on a."""
    out = b.run("machine start ann editor") + b.run("machine start ann")
    check("machines: starting programs there is off at first", "doesn't allow this machine to start anything" in out and "startd" not in a.run("ps"), out)
    a.run("write /private do not show")
    a.put("/apps/probe.py", """import os, planpi, time
from window import Window
w = Window("Probe")
def t(f, *a):
    try: return repr(f(*a))
    except Exception as e: return type(e).__name__
def rd(p):
    with open(p) as f: return f.read()
def wr(p):
    with open(p, "w") as f: f.write("w")
def net():
    import socket
    socket.create_connection(("10.0.2.2", 80), 3)
w.add("text", "t", " ".join([t(rd, "/private"), t(rd, "/machines/bob"), t(wr, "/apps/x.py"), t(os.listdir, "/far"), t(planpi.spawn, "/apps/editor.py"), t(net), t(wr, "/home/documents/made"), t(os.listdir, "/home/documents")]))
for e in w.events(): pass
""")
    for wrong, why in ("nothing", "there is no program"), ("machines", "can't be started"), ("stats", "can't be started"), ("browser", "can't be started"), ("/bin/../bin/cat.py", "can't be started"):
        out = a.run("machine allow bob " + wrong)
        check(f"machines: can't be allowed: {wrong}", why in out, out)
    a.run("machine allow bob editor probe calculator")
    until("a program that may start them", a, "ps", "user +startd.py")
    out = until("what may be started is known there", b, "machine start ann", "probe", 30)
    check("machines: only that", re.search(r"calculator\s+editor\s+probe\s+planpi", out), out)
    out = b.run("machine start ann probe")
    check("machines: starts a program there", "machine:" not in out, out + a.run("cat /far/log"))
    out = until("and its window is here", b, "cat /windows/Probe/t/contents", "Error", 20)
    check("machines: with limits, it sees only the shared folder", "FileNotFoundError FileNotFoundError PermissionError FileNotFoundError PermissionError PermissionError None ['made']" in out.replace("\r\n", " "), out)
    out = a.run("ps") + a.run("ls /home/shared/bob") + a.run("cat /home/spaces/from-bob") + a.run("ls /windows")
    check("machines: it runs there, in user mode", re.search("user +probe.py", out) and "made" in out and "limits: yes" in out and "Probe" not in out, out)
    out = b.run("machine start ann paint")
    check("machines: no other program", "doesn't allow that program" in out, out)
    b.put("/ask.py", "import planpi\nfor p in ('/apps/paint.py', '/private', '/apps/../bin/cat.py', 5): planpi.append('/far/ann/start', f'deadbeef {p}\\n')\n")
    b.run("/ask.py")
    until("not even if its connection is asked directly", b, "cat /far/ann/answers", "deadbeef that program isn't allowed there")
    a.put("/ask.py", "import planpi\nfor p in ('/apps/paint.py', '/private', '/apps/../bin/cat.py', 'x' * 9000): planpi.append('/far/bob/asked', f'deadbeef {p}\\n')\n")
    a.run("/ask.py")
    until("and not if the program for connections were broken into", a, "cat /far/log", "wanted to start /apps/paint.py, which isn't allowed")
    out = a.run("ps")
    check("machines: nothing was started, and it goes on", "paint" not in out and "cat.py" not in out and "startd" in out, out)
    a.put("/home/spaces/from-bob", "/windows: /far/bob/windows\neverything else: as usual\n")
    out = b.run("machine start ann calculator")
    check("machines: not in a space without limits", "couldn't be started" in out and "calculator" not in a.run("ps"), out)
    a.run("rm /home/spaces/from-bob")
    out = b.run("machine start ann calculator")
    check("machines: a space with limits is made again", "machine:" not in out, out + a.run("cat /far/log")[-600:] + a.run("cat /home/spaces/from-bob"))
    until("a second one", b, "ls /windows", r"Calculator.*Probe|Probe.*Calculator")
    b.put("/x.py", "import planpi\nplanpi.append('/windows/Calculator/events', 'close\\n')\n")
    b.run("/x.py")
    until("closing its window here ends it there", a, "ps", r"^(?!.*calculator)")
    for _ in range(5):
        time.sleep(2.7)
        b.run("machine start ann calculator")
    time.sleep(2.7)
    out = b.run("machine start ann calculator")
    check("machines: not more than six", "are running there already" in out, out + a.run("ps"))

    # a program that wants another one
    for line in a.run("ps").split("\n"):
        if "calculator.py" in line or "probe.py" in line:
            a.run("kill " + re.search(r"\d+", line)[0])
    a.run("write /home/shared/bob/letter.txt dear")
    a.run("machine allow bob files probe calculator")
    until("the list has changed", b, "machine start ann", "files", 30)
    time.sleep(10)
    b.run("machine start ann files")
    until("Files of the other machine", b, "ls /windows", "Files", 20)
    time.sleep(1.5)
    b.put("/tell.py", "import planpi, sys\nW = [n for n in __import__('os').listdir('/windows') if n.startswith('Files')][0]\nplanpi.append('/windows/' + W + '/events', ' '.join(sys.argv[1:]) + '\\n')\n")
    b.put("/enter.py", "import planpi, sys\nfrom window import change\nW = '/windows/Files'\nchange(W + '/path', sys.argv[1])\nplanpi.append(W + '/events', 'enter path\\n')\n")
    b.run("/enter.py /home/documents")
    until("in the shared folder", b, "cat /windows/Files/list/contents", "letter.txt")
    row = [l for l in b.run("cat /windows/Files/list/contents").split("\n") if "\t" in l or l.startswith(("made", "letter"))]
    at = next(i for i, l in enumerate(row) if "letter" in l)
    b.run(f"/tell.py open {at} list")
    out = until("it says that the editor isn't allowed", b, "cat '/windows/Files 2/a text/contents' '/windows/Files 2/contents'", "may not be started from")
    b.run("rm '/windows/Files 2'")
    a.run("machine allow bob files editor probe calculator")
    until("now it is", b, "machine start ann", "editor", 30)
    b.run(f"/tell.py open {at} list")
    until("Files opens the text in the editor", b, "cat /windows/Editor/text/contents", "dear", 20)
    out = a.run("ps")
    check("machines: that has limits, too", re.search("user +editor.py", out) and "kernel  editor.py" not in out, out)
    b.put("/sel.py", f"from window import change\nchange('/windows/Files/list', selected={at})\n")
    for item in 5, 7:                               # Copy, Paste
        b.run("/sel.py")
        time.sleep(1)
        b.run(f"/tell.py menu {item} list")
        time.sleep(1.5)
    until("copy and paste in Files", a, "ls /home/shared/bob", "letter 2.txt")
    a.put("/ask.py", "import planpi\nfor x in ('[\"deadbeef\", \"/apps/paint.py\"]', '[\"deadbeef\", \"/bin/cat.py\", \"/private\"]', '{', '[]', '[5, 5]', '[\"deadbeef\", [], 1]', '[' * 5000, '[\"x\"]'): planpi.append('/far/bob/requests/asked', x + '\\n')\n")
    a.run("/ask.py")
    until("nothing else can be asked for", a, "cat /far/bob/requests/answers", "deadbeef paint.py may not.*deadbeef cat.py may not")
    out = a.run("ps")
    check("machines: and strange requests do nothing", "startd.py" in out and "paint" not in out and "cat.py" not in out, out)
    for line in out.split("\n"):
        if "files.py" in line or "editor.py" in line:
            a.run("kill " + re.search(r"\d+", line)[0])
    a.run("machine allow bob editor probe calculator")

    # not without a connection
    a.put("/wait.py", "t = open('/bin/startd.py').read()\nopen('/bin/startd.py', 'w').write(t.replace('WAIT = 120', 'WAIT = 6'))\n")
    a.admin("/wait.py")
    a.run("kill " + re.search(r"\d+", [l for l in a.run("ps").split("\n") if "startd.py" in l][0])[0])
    for line in a.run("ps").split("\n"):
        if "calculator.py" in line or "probe.py" in line:
            a.run("kill " + re.search(r"\d+", line)[0])
    a.run("/bin/startd.py &")
    time.sleep(1)
    b.run("machine start ann probe")
    until("runs once more", a, "ps", "probe.py")
    b.run("machine off")
    until("stops when the connection stays away", a, "ps", r"^(?!.*probe\.py)", 60)
    out = b.run("machine start ann probe")
    check("machines: says that connections are off", "connections are off" in out, out)
    b.run("machine on")
    until("and can be started again after that", b, "machine start ann", "probe", 60)
    b.run("machine start ann probe")
    until("really", a, "ps", "probe.py")
    a.run("machine allow bob")
    until("stops when it isn't allowed any more", a, "ps", r"^(?!.*probe\.py)")
    until("and what starts them ends, too", a, "ps", r"^(?!.*startd)")
    until("nothing can be started now", b, "machine start ann", "doesn't allow this machine", 30)
    until("the connection is there again", a, "machine", "windows there: connected", 30)


def numbers(vm, column):
    """[(name of a machine and what is wrong with it, the values below it)] in the window of stats; the first graph is cpu."""
    text = vm.run("cat /windows/stats/graphs/contents").replace("\r", "")
    return ([re.sub(r"^\S+ ", "", t) for t in re.findall(r"text \d+ 14 120 sans-bold (.*)", text)] + ["", ""])[column], [float(v) for v in re.findall(r"text \d+ 33 110 sans #202020 ([\d.]+)%", text)]


def stats(a, b):
    """What the other machine is doing, in the window of /apps/stats.py."""
    def shows(title, vm, right, seconds=25):
        end = time.time() + seconds
        while not right():
            if time.time() > end:
                check("machines: stats: " + title, False, vm.run("cat /windows/stats/graphs/contents") + vm.run("cat /far/log")[-600:] + vm.run("ps"))
            time.sleep(0.4)
        check("machines: stats: " + title, True)

    connected = lambda: len(re.findall("ann: connected from", b.run("cat /far/log")))
    before = connected()
    b.run("/apps/stats.py ann -ul &")
    shows("not without permission", b, lambda: numbers(b, 1)[0] == "ann: not allowed there" and len(numbers(b, 1)[1]) == 1)
    check("machines: stats: and nothing is said", "cycles" not in b.run("cat /far/ann/stats"))
    a.run("machine stats bob yes")
    check("machines: stats: allowed", "may see the stats" in a.run("machine") and "stats: yes" in a.run("cat /machines/bob"))
    shows("side by side", b, lambda: numbers(b, 1)[0] == "ann" and len(numbers(b, 1)[1]) == 2)
    check("machines: stats: the connection stayed", connected() == before)
    a.put("/spin.py", "while 1: pass\n")
    a.run("/spin.py &")
    shows("the other one is busy, this one isn't", b, lambda: len(v := numbers(b, 1)[1]) == 2 and v[1] > 90 and v[0] < 70)
    a.run("/apps/stats.py bob &")
    shows("the other way, it isn't allowed", a, lambda: numbers(a, 1)[0] == "bob: not allowed there")
    b.run("machine stats ann yes")
    shows("until it is", a, lambda: numbers(a, 1)[0] == "bob" and len(numbers(a, 1)[1]) == 2)
    if "SHOTS" in os.environ:
        time.sleep(float(os.environ.get("STAY", 0)))
        b.run("desktop")
        m = Mouse(b)
        time.sleep(3)
        shot(m, "stats-two")
        b.keys("f12")
    a.run("kill " + re.search(r"\d+", [l for l in a.run("ps").split("\n") if "spin.py" in l][0])[0])
    a.run("write /windows/stats/events close")
    b.run("machine stats ann no")
    a.run("machine stats bob no")
    shows("and no longer", b, lambda: numbers(b, 1)[0] == "ann: not allowed there")
    a.run("machine stats bob yes")
    shows("allowed again", b, lambda: numbers(b, 1)[0] == "ann" and len(numbers(b, 1)[1]) == 2)
    b.run("machine off")
    shows("without connections", b, lambda: numbers(b, 1)[0].startswith("ann: connections are off"))
    b.run("machine on")
    shows("and again with them", b, lambda: numbers(b, 1)[0] == "ann" and len(numbers(b, 1)[1]) == 2, 60)
    menu = re.search(r"menu: (.*)", b.run("cat /windows/stats/graphs/contents"))[1].strip().split("|")
    check("machines: stats: the menu has the machines", menu[-2:] == ["drop this machine", "drop ann"], menu)
    b.run(f"write /windows/stats/events menu {len(menu) - 2} graphs")
    shows("only the other one", b, lambda: numbers(b, 0)[0] == "ann" and numbers(b, 1)[0] == "")
    b.run("write /windows/stats/events close")
    time.sleep(1.5)
    seen = b.run("python -c \"import planpi; print(planpi.changes('/far/ann/stats'))\"")
    time.sleep(3)
    check("machines: stats: nobody looks, nothing is sent", seen == b.run("python -c \"import planpi; print(planpi.changes('/far/ann/stats'))\""), seen)
    b.run("/apps/stats.py &")
    shows("kept for the next time", b, lambda: numbers(b, 0)[0] == "ann" and numbers(b, 1)[0] == "")
    b.run("write /windows/stats/events close")
    b.run("rm /home/settings/stats")
    a.run("machine stats bob no")
    until("the windows are still there", b, "ls /windows", "Hello")


PUSHES = r"""
def one(**k): return dict({"do": "move", "number": "0123abcd", "at": 0, "size": 40}, **k)
ALL = [[(one(number="../../home"), b"x")], [(one(number=5), b"x")], [(one(at=-1), b"x")], [(one(size=-1), b"x")], [(one(), b"")], [(one(size=10), b"x" * 11)], [(one(at="0"), b"x")],
       [({"do": "move"}, b"x")], [(one(), b"x" * 10), (one(at=20), b"x" * 10)], [(one(), b"x" * 10), (one(at=10, size=90), b"x" * 10)],
       [(one(at=5), b"x")], [(one(size=2000000000), b"x")], [({"do": "moved", "number": "0123abcd", "wrong": ""}, b"")], [(one(), b"\xff" * 40)], [(one(), b"\0" * 40)], [(one(), b"\0\0\0\2{}" + b"x" * 34)]]
for i, what in enumerate(ALL):
    t = meet(); send(t, {"do": "hello", "version": 1, "moves": True})
    end, got = time.time() + 3, b""
    try:
        for head, data in what: send(t, head, data)
        while time.time() < end:
            try: d = t.recv(5000)
            except OSError as e:
                if e.errno == 104: break
                continue
            if not d: break
            got += d
    except OSError: pass
    at = got.find(b'"moved"')
    print("push", i, "cut" if time.time() < end else "answered" if at >= 0 else "quiet")
    t.close(); time.sleep(0.3)
print("all pushed")
"""


def pushes(a, b, start):
    """A machine that sends something else than programs."""
    for allowed in "no", "yes":
        b.run(f"machine moves ann {allowed}")
        a.put("/pushes.py", start + PUSHES)
        a.send("/pushes.py")
        out = a.wait("all pushed", 300)
        a.prompt()
        got = dict(re.findall(r"push (\d+) (\w+)", out))
        print("     ", " ".join(got.values()))
        check(f"machines: hostile: pieces of programs, allowed: {allowed}", len(got) == 16 and all(got[str(i)] == "cut" for i in range(8)) and got["12"] == "quiet"
              and all(got[str(i)] == "answered" for i in (11, 13, 14, 15)) and (allowed == "no" or got["8"] == got["9"] == "cut"), out)
    check("machines: hostile: nothing runs, nothing is left", "arriving" not in b.run("ls /far/ann") and "moved" not in b.run("ls /home/spaces"), b.run("ls /far/ann") + b.run("ls /home/spaces"))
    b.run("machine moves ann no")


LIES = r"""
GOOD = "time: %d.00\ncycles: 9\nidle: 1\nload: 1.00\nmemory: 5\nfree: 9\nswitches: 1\ninterrupts: 1\ncalls: 1\nbytes in: 1\nbytes out: 1\n"
ALL = ["", "x", "cycles: 5", "cycles: -5\n", "cycles: 1e9\n", "a/b: 5\n", "cycles: 5\n\nfill 0 0 9 9 #fff\n", "wrong: \x1b[2J\n", "wrong: " + "x" * 90 + "\n", "cycles: 5\n" * 900, b"\xff\xfe\n"]
for i, text in enumerate(ALL + [None]):
    t = meet(); send(t, {"do": "hello", "version": 1, "stats": True}); send(t, {"do": "stats"}, b"time: 666\n")
    end, asked, got = time.time() + 12, 0, b""
    try:
        while time.time() < end:
            try: d = t.recv(5000)
            except OSError as e:
                if e.errno == 104: break
                continue
            if not d: break
            got += d
            n, got = got.count(b'"look"'), got[-5:]
            for _ in range(n):
                asked += 1
                send(t, {"do": "stats"}, (GOOD % asked).encode() if text is None else text if isinstance(text, bytes) else text.encode())
        else: print("kept", i, asked)
        if time.time() < end: print("cut", i, asked)
    except OSError: print("cut", i, asked)
    t.close(); time.sleep(0.3)
print("all told")
"""


def lies(a, b, start):
    """A machine that says strange things when it is asked what it is doing."""
    b.run("/apps/stats.py ann -um &")
    a.put("/lies.py", start + LIES)
    a.send("/lies.py")
    out = a.wait("all told", 300)
    a.prompt()
    for i in range(11):
        check(f"machines: hostile: stats {i}", re.search(rf"cut {i} [1-9]", out), out)
    check("machines: hostile: numbers that can't be are only numbers", re.search(r"kept 11 [1-9]", out), out)
    text = b.run("ps") + b.run("cat /windows/stats/graphs/contents")
    check("machines: hostile: stats goes on", "stats.py" in text and "sans-bold #202020 ann" in text, text)
    b.run("write /windows/stats/events close")


def hostile(a, b, key, port):
    tests = [
        ("no version", [{"do": "hello"}, {"do": "nothing"}, {"do": "set"}]),
        ("no json", [b"\xff\xfe{{{\n"]), ("a list", [b"[1,2]\n"]), ("a number for do", [{"do": 5, "path": 5}]), ("deep", [b"[" * 100000]),
        ("up", [{"do": "folder", "path": "W/../../etc"}]), ("dots", [{"do": "folder", "path": "W/.."}]), ("hidden", [{"do": "folder", "path": "W/.x"}]),
        ("empty", [{"do": "folder", "path": "W//x"}]), ("absolute", [{"do": "folder", "path": "/home/settings"}]), ("long", [{"do": "folder", "path": "W/" + "x" * 300}]),
        ("too deep", [{"do": "folder", "path": "W" + "/x" * 12}]),
        ("path of a file", [{"do": "file", "path": "W/../../settings", "at": 0, "new": True, "last": True}]),
        ("contents as a file", [{"do": "file", "path": "W/contents", "at": 0, "new": True, "last": True}]),
        ("events as a file", [{"do": "file", "path": "W/events", "at": 0, "new": True, "last": True}]),
        ("behind the end", [{"do": "file", "path": "W/p", "at": 1 << 28, "new": False, "last": True}]),
        ("negative", [{"do": "file", "path": "W/p", "at": -5, "new": False, "last": True}]),
        ("lines in a property", [{"do": "set", "path": "W", "n": 1, "set": {"title": "a\nmachine: x"}, "gone": [], "text": False}]),
        ("a property's name", [{"do": "set", "path": "W", "n": 1, "set": {"a: b\nc": "x"}, "gone": [], "text": False}]),
        ("no list of programs", [{"do": "apps", "names": 5}]), ("no answer", [{"do": "started", "number": [], "wrong": 5}]),
        ("many windows", [{"do": "folder", "path": f"n{i}"} for i in range(40)]),
    ]
    source = HOSTILE.replace("KEY", repr(key)).replace("PORT", str(port)).replace("TESTS", "ujson.load(open('/tests'))", 1)
    source = source.replace("for name, what in", "import planpi\nfor name, what in")
    # JSON has no bytes: those are marked
    plain = [(n, [{"raw": x.decode("latin1")} if isinstance(x, bytes) else x for x in w]) for n, w in tests if n != "deep"]
    source = source.replace("else send(t, x)", "else send(t, bytes(ord(c) for c in x['raw']) if 'raw' in x else x)")
    source = source.replace("t = new()\nsend(t, {\"do\": \"folder\", \"path\": \"Kind\"})", "t = new(); send(t, b'[' * 100000); print('cut' if cut(t) else 'OPEN', 'deep'); t.close(); time.sleep(0.3)\nt = new()\nsend(t, {\"do\": \"folder\", \"path\": \"Kind\"})")
    a.put("/tests", json.dumps(plain, indent=0))
    a.put("/bad.py", source)
    settings = b.run("cat /home/settings/general")
    b.run("write /clipboard mine")
    a.send("/bad.py")
    out = a.wait("ready", 300)
    for name, _ in tests:
        check(f"machines: hostile: {name}", re.search(rf"cut {re.escape(name)}\r", out), out)
    contents = until("hostile: its own window", b, "cat /windows/Kind/contents", "machine: .*text", 5)
    check("machines: hostile: can't look like a window of this machine", "machine: ann" in contents and "you" not in contents and "pid" not in contents, contents)
    check("machines: hostile: can't show the console", "kind: box" in b.run("cat /windows/Kind/t/contents"))
    check("machines: hostile: can't change the clipboard", "mine" in b.run("cat /clipboard"))
    a.prompt()
    lies(a, b, source[:source.index("import planpi\nfor name, what in")])
    pushes(a, b, source[:source.index("import planpi\nfor name, what in")])
    out = b.run("cat /home/settings/general")
    check("machines: hostile: nothing else has changed", out == settings and "x" not in b.run("ls /windows").split(), out)
    until("hostile: all its windows are gone", b, "ls /windows", r"^(?!.*(Kind|Bad|\bW\b))")


if __name__ == "__main__":
    machines(sys.argv[1])
