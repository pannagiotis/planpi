"""stats and /proc/stats."""
import os, re, shutil, sys, time

from smoke import VM, check
from desktop import Mouse
from term9 import out

NAMES = ["time", "cycles", "idle", "load", "memory", "free", "switches", "interrupts", "calls", "packets in", "bytes in", "packets out", "bytes out"]


def stats(kernel):
    vm = VM(kernel, "128M")
    try:
        numbers(vm)
        window(vm)
    finally:
        if "SHOTS" in os.environ:
            Mouse(vm).pixels()
            shutil.copy(vm.tmp.name + "/screen.ppm", os.environ["SHOTS"] + "/stats.ppm")
        vm.close()


def look(vm):
    return {k: float(v) for k, v in (line.split(": ") for line in out(vm, "cat /proc/stats").strip().split("\n"))}


def busy(a, b):
    return 100 - 100 * (b["idle"] - a["idle"]) / (b["cycles"] - a["cycles"])


def numbers(vm):
    a = look(vm)
    check("stats: the kernel's numbers", list(a) == NAMES, a)
    time.sleep(3)
    b = look(vm)
    check("stats: they only grow", all(b[k] >= a[k] for k in NAMES if k != "free"), (a, b))
    check("stats: nothing to do", busy(a, b) < 40, busy(a, b))
    vm.put("/spin.py", "while 1: pass\n")
    pid = re.search(r"pid (\d+)", vm.run("/spin.py &"))[1]
    a = look(vm)
    time.sleep(3)
    b = look(vm)
    check("stats: a busy program", busy(a, b) > 90 and (b["load"] - a["load"]) / (b["time"] - a["time"]) > 0.8, (a, b))
    vm.run(f"kill {pid}")
    a = look(vm)
    vm.run("ping 10.0.2.2")
    b = look(vm)
    check("stats: the network", b["bytes in"] > a["bytes in"] and b["packets out"] > a["packets out"], (a, b))
    for command, answer in (("write /proc/stats x", "write failed"), ("rm /proc/stats", "cannot remove")):
        text = out(vm, command)
        check("stats: not possible: " + command, answer in text, text)
    vm.put("/limited.py", "try: print(open('/proc/stats').read())\nexcept OSError as e: print(type(e).__name__)\n")
    vm.put("/limits/limited.py", "read: /lib\n")
    text = out(vm, "/limited.py")
    check("stats: not for limited programs", "Error" in text and "cycles" not in text, text)
    vm.put("/limits/limited.py", "read: /lib /proc\n")
    text = out(vm, "/limited.py")
    check("stats: nor with all of /proc", "Error" in text and "cycles" not in text, text)
    vm.put("/limited.py", "import os\nprint(open('/proc/stats').read())\nfor f in (lambda: open('/proc/stats', 'w'), lambda: open('/proc/1/status'), lambda: os.listdir('/proc')):\n    try: f(); print('OPEN')\n    except OSError as e: print('no')\n")
    vm.put("/limits/limited.py", "read: /lib /proc/stats\n")
    text = out(vm, "/limited.py")
    check("stats: only if their file names it, and nothing else there", "cycles: " in text and text.count("no\n") == 3 and "OPEN" not in text, text)


def window(vm):
    contents = "cat /windows/stats/graphs/contents"
    names = lambda: re.findall(r"sans-bold #202020 (\w+)", out(vm, contents))

    def until(what, right, times=40):
        for _ in range(times):
            if ok := right():
                break
            time.sleep(0.3)
        check("stats: " + what, ok, out(vm, "ls /windows") + out(vm, contents)[-1500:])

    vm.run("desktop")
    time.sleep(2)
    check("stats: an option that isn't one", "usage" in out(vm, "/apps/stats.py -z"))
    check("stats: a machine that isn't there", "there is no machine bob" in out(vm, "/apps/stats.py bob"))
    check("stats: seconds that are none", "-T needs" in out(vm, "/apps/stats.py -T x"))
    pid = re.search(r"pid (\d+)", vm.run("/apps/stats.py &"))[1]
    until("the usual graphs", lambda: names() == ["cpu", "load", "mem", "ether", "context", "syscall"])
    vm.run("/spin.py &")
    until("the processor is busy", lambda: re.search(r"#202020 (9\d|100)%", out(vm, contents)))
    time.sleep(float(os.environ.get("STAY", 4)))
    cpu = lambda: float(re.search(r"cpu: ([\d.]+)", out(vm, f"cat /proc/{pid}/status"))[1])
    vm.run("kill " + re.search(r"(\d+) .*spin.py", vm.run("ps"))[1])
    a, first, all = look(vm), cpu(), time.time()
    time.sleep(10)
    b, second = look(vm), cpu()
    print("      stats itself: %.1f%% of the processor, the whole machine: %.1f%%" % (100 * (second - first) / (time.time() - all), busy(a, b)))
    m = Mouse(vm)
    m.move(900, 500)
    vm.run("python -c \"import window; window.change('/windows/stats', x=30, y=40)\"")
    x, y = 30, 40
    time.sleep(1)
    pixel = m.pixels()[2]
    check("stats: it is on the screen", pixel(x + 3, y + 24 + 3) == 0xFFAAAA, hex(pixel(x + 3, y + 27)))
    if "SHOTS" in os.environ:
        shutil.copy(vm.tmp.name + "/screen.ppm", os.environ["SHOTS"] + "/stats1.ppm")
    vm.run("write /windows/stats/events menu 1 graphs")
    until("dropped", lambda: names() == ["cpu", "mem", "ether", "context", "syscall"] and "add load" in out(vm, contents))
    vm.run("write /windows/stats/events menu 7 graphs")
    until("added, with its past", lambda: "intr" in names())
    vm.run("python -c \"import window; window.change('/windows/stats', width=400, height=600)\"")
    vm.run("write /windows/stats/events resize 400 600")
    until("another size", lambda: "fill 0 500 83 99 " in out(vm, contents))
    vm.run("write /windows/stats/events close")
    until("closed", lambda: "stats" not in vm.run("ps").split("ps", 1)[1])
    vm.run("/apps/stats.py &")
    until("the graphs of the last time", lambda: names() == ["cpu", "mem", "ether", "context", "intr", "syscall"])
    vm.run("write /windows/stats/events close")
    until("closed again", lambda: "stats" not in vm.run("ps").split("ps", 1)[1])
    vm.run("/apps/stats.py -ml -T 0.5 &")
    until("those asked for", lambda: names() == ["load", "mem"])
    vm.run("write /windows/stats/events close")
    until("closed once more", lambda: "stats" not in vm.run("ps").split("ps", 1)[1])

    # as large as the screen, all graphs, and full
    pid = re.search(r"pid (\d+)", vm.run("/apps/stats.py -ulmertcis -T 0.1 &"))[1]
    until("all graphs", lambda: len(names()) == 9)
    vm.run("python -c \"import window; window.change('/windows/stats', x=0, y=30, width=1000, height=700)\"")
    vm.run("write /windows/stats/events resize 1000 700")
    for _ in range(30):                         # something to see
        vm.run("ls /lib")
        time.sleep(float(os.environ.get("STAY", 0)) / 30)
    size = lambda: out(vm, "python -c \"print(open('/windows/stats/graphs/1.ppm', 'rb').read(15))\"")
    until("as large as the screen", lambda: "916 700" in size())
    check("stats: it goes on", f" {pid} " in vm.run("ps"), vm.run("ps"))


if __name__ == "__main__":
    stats(sys.argv[1])
    print("all passed")
