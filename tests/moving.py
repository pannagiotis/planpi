"""Two machines with Plan Π: a program that is running goes on on the other one, or a copy of it does."""
import re, time

from machines import Two, until
from smoke import check

PROGRAM = r'''import math, os, random, sys, time
import planpi
from window import Window
os.makedirs("/home/games/t", exist_ok=True)
random.seed(5)
deep = {"numbers": [random.random() for _ in range(50000)], "text": "Ελλάδα"}
total = sum(deep["numbers"])
out = open("/home/games/t/log", "w")
out.write("first\n")
w = Window("Counter", width=300, height=200, x=100, y=100)
w.add("text", "n", "0", x=8, y=8)
w.add("field", "f", "typed", x=8, y=40)
w.add("button", "ok", "OK", x=8, y=80, width=60)
w.add("box", "in", x=8, y=120, width=100, height=50)
w["in"].add("text", "deeper", "inside", x=1, y=1)
begun, clock, n = time.ticks_ms(), time.time(), 0

def level(k):
    """In the middle of calls, with numbers in the processor's registers."""
    if k:
        x = math.sqrt(k + 0.25)
        level(k - 1)
        assert x == math.sqrt(k + 0.25)
        return
    global n
    for e in w.events(every=0.2):
        if e.kind == "tick":
            n += 1
            w["n"].text = f"{n}"
        if e.kind == "click":
            good = sum(deep["numbers"]) == total and deep["text"] == "Ελλάδα"
            out.write(f"clicked {w['f'].text}\n")
            out.flush()
            with open("/home/games/t/more", "a") as f:
                f.write("x")
            w.add("text", "new", f"good {good} pid {os.getpid() == planpi.getpid()} {os.getpid()} seconds {(time.ticks_ms() - begun) // 1000} {int(time.time() - clock)} next {random.random()}", x=8, y=60)
            n = 1000
        if e.kind == "key":
            raise SystemExit

level(20)
'''


def moving(kernel):
    two = Two(kernel)
    try:
        use(two.a, two.b, two.port + 1)
    finally:
        two.close()


def use(a, b, port):
    key = re.search(r"[0-9A-Z]{5}(-[0-9A-Z]{5}){3}", b.run("machine key"))[0]
    b.run(f"machine add ann 10.0.2.2 {key} here")
    b.run("machine on")
    a.run(f"machine add bob 10.0.2.2:{port} {key} there")
    a.put("/home/count.py", PROGRAM)
    a.run("python /home/count.py &")
    until("a program runs", a, "cat /windows/Counter/n/contents", r"\n\d+planpi")
    out = a.run("machine move bob count")
    check("moving: not without connections", "connections are off" in out, out)
    a.run("machine on")
    until("they are connected", a, "machine", "windows there: connected", 60)
    out = a.run("machine move bob nothing")
    check("moving: names what there is", "There are: count" in out, out)
    out = a.run("machine move bob count")
    check("moving: only where it is allowed", "may not be moved there" in out, out)
    before = number(a)
    until("and then it goes on here", a, "cat /windows/Counter/n/contents", rf"\n(?!{before}p)\d+planpi")
    b.run("machine moves ann yes")
    check("moving: allowed now", "may move here" in b.run("machine"))
    until("which starts what makes them", b, "ps", "startd.py")

    # a copy
    b.run("desktop")                                # it removes windows whose program has ended
    b.run("mkdir /windows/Counter")                 # its name is taken there
    before = number(a)
    began = time.time()
    out = a.run("machine copy bob count")
    print(f"      (a copy: {time.time() - began:.1f}s)")
    check("moving: a copy", "It goes on on bob" in out, out + b.run("cat /far/log"))
    out = until("which has its window there", b, "cat '/windows/Counter 2/contents'", "title: Counter")
    check("moving: in a space with limits", "space: moved-ann" in out and re.search(r"pid: \d+", out), out)
    until("and counts on", b, "cat '/windows/Counter 2/n/contents'", r"\n\d+planpi")
    check("moving: from where it was", int(re.search(r"\n(\d+)planpi", b.run("cat '/windows/Counter 2/n/contents'"))[1]) >= before)
    check("moving: and here, too", number(a) >= before and "count.py" in a.run("ps"))
    time.sleep(3)
    check("moving: the desktop there leaves it alone", "Counter 2" in b.run("ls /windows"))
    click(b, "Counter 2")
    out = until("all it knows is right", b, "cat '/windows/Counter 2/new/contents'", r"good True pid True \d+ seconds \d+ \d+ next 0\.\d+")
    there = re.search(r"next (\S+)", out)[1]
    seconds = re.search(r"seconds (\d+) (\d+)", out)
    check("moving: time has gone on for it", abs(int(seconds[1]) - int(seconds[2])) < 3, out)
    click(a, "Counter")
    out = until("and the first one goes the same way by itself", a, "cat /windows/Counter/new/contents", r"good True pid True")
    check("moving: they were the same", re.search(r"next (\S+)", out)[1] == there, out + there)
    out = b.run("cat /home/shared/ann/home/games/t/log")
    check("moving: its open file came along", "first" in out and "clicked typed" in out, out)
    check("moving: and its program", "deep" in b.run("cat /home/shared/ann/home/count.py"))
    check("moving: nothing of the machine's own home has changed", "No such" in b.run("ls /home/games/t") or "no" in b.run("ls /home/games/t").lower())
    b.put("/do.py", "import planpi\nplanpi.append('/windows/Counter 2/events', 'key 27\\n')\n")
    b.run("/do.py")
    until("it ends when it wants to", b, "ls /proc", r"^(?!.*Counter 2)")
    until("and is gone", b, "ps", r"^(?!.*count.py)")
    b.run("rm -r '/windows/Counter 2'")

    # and all of it
    out = a.run("machine move bob Counter")
    check("moving: by the title of its window", "It goes on on bob" in out, out + b.run("cat /far/log"))
    check("moving: it isn't here any more", "count.py" not in a.run("ps") and "Counter" not in a.run("ls /windows"))
    until("but there", b, "ps", "count.py")
    until("where it counts on", b, "cat '/windows/Counter 2/n/contents'", r"\n1\d\d\dplanpi")

    # what can't move
    a.put("/home/wait.py", "from window import Window\nimport planpi\nw = Window('Waits')\nplanpi.run('/home/long.py')\n")
    a.put("/home/long.py", "import time\ntime.sleep(1000)\n")
    a.run("python /home/wait.py &")
    until("one that waits for another", a, "ls /windows", "Waits")
    time.sleep(1)
    out = a.run("machine move bob wait")
    check("moving: can't move", "can't be interrupted" in out, out)
    a.run("kill %d" % pid(a, "wait.py"))
    a.run("kill %d" % pid(a, "long.py"))

    # nothing that comes is believed
    b.put("/bad.py", BAD)
    b.run("python /bad.py > /home/bad.log &")
    out = until("nonsense makes no program, or one that ends by itself", b, "tail -n 3 /home/bad.log", "all done|Traceback", 400)
    check("moving: all of it", "all done" in out, out)
    print("      " + re.search("made .*", out)[0])
    check("moving: and nothing is left of it", "Nonsense" not in b.run("ls /windows") and "bad" not in b.run("ps"), b.run("ps"))


BAD = r'''import os, random, struct, time
import _moving, moving, planpi
pid = planpi.spawn("/home/shared/ann/home/count.py")
for _ in range(100):
    if any(p[0] == pid for p in moving.programs()):
        break
    time.sleep(0.1)
time.sleep(1)
held = moving.Held(pid)
held.write("/home/t.good")
planpi.kill(pid)
time.sleep(0.3)
with open("/home/t.good", "rb") as f:
    good = f.read()
at = 4 + int.from_bytes(good[:4], "big")
made = refused = 0
random.seed(1)
for k in range(150):
    bad = bytearray(good)
    if k < 72:                                      # each of the numbers in the head
        struct.pack_into("<I", bad, at + k // 4 * 4, random.choice((0, 0xFFFFFFFF, 0xC0000000, 0x100000, 0x80000000, random.getrandbits(32))))
    elif k < 80:
        bad[at + 72:at + 72 + 512] = os.urandom(512)     # the state of the floating point unit
    elif k < 90:
        bad = bad[:random.randrange(len(bad))]
    else:
        for _ in range(random.choice((1, 20, 3000))):
            bad[random.randrange(4, len(bad))] = random.getrandbits(8)
    with open("/home/t.bad", "wb") as f:
        f.write(bad)
    print(k, flush=True)
    try:
        new = moving.make("/home/t.bad", "ann")
        made += 1
        time.sleep(0.05)
        planpi.kill(new)
    except (ValueError, OSError, MemoryError) as e:
        refused += 1
print("made", made, "refused", refused)
for w in os.listdir("/windows"):
    if "ounter" in w:
        moving._delete("/windows/" + w)
print("all done")
'''


def pid(vm, name):
    return int(re.search(rf"(\d+) [^\n]*{re.escape(name)}", vm.run("ps"))[1])


def number(vm):
    return int(re.search(r"\n(\d+)planpi", vm.run("cat /windows/Counter/n/contents"))[1])


def click(vm, window):
    vm.put("/do.py", f"import planpi\nplanpi.append('/windows/{window}/events', 'click ok\\n')\n")
    vm.run("/do.py")


if __name__ == "__main__":
    import sys
    moving(sys.argv[1])
