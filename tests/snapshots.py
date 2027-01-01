"""Snapshots, files that are only half written when the power goes, and a damaged disk. Usage: snapshots.py [KERNEL]"""
import os, re, struct, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from smoke import VM, check

TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../tools/disk.py")

HALF = """import time
f = open('/home/text', 'w')
f.write('new ' * 10)
g = open('/home/large', 'wb')
g.write(b'n' * 100000)
print('writing')
time.sleep(60)
"""


def snapshots(kernel):
    with tempfile.TemporaryDirectory() as tmp:
        image = os.path.join(tmp, "disk.img")

        def tool(*what): return subprocess.run([sys.executable, TOOL, image, *what], capture_output=True, text=True)
        def boot(when="2030-03-01T12:00:00", **more): return VM(kernel, "128M", disk=image, extra=("-rtc", "base=" + when), **more)

        def off(vm):
            vm.send("poweroff")
            check("snapshots: poweroff", vm.p.wait(20) == 0)
            vm.close()

        def made(vm):
            found = re.search(r"/snapshots/\S+", out := vm.run("snapshot"))
            return found[0] if found else out

        with open(image, "wb") as f:
            f.truncate(1 << 30)
        vm = boot(usual=True)
        vm.run("cd /home")
        vm.run("write /home/text one")
        vm.put("/home/big.py", "open('/home/large', 'wb').write(bytes(range(256)) * 4000)\n")
        vm.run("big.py")
        t = time.time()
        first = made(vm)
        check(f"snapshots: one is made ({time.time() - t:.1f} s)", first == "/snapshots/2030/0301-1", first)
        used = lambda: vm.run("df")
        before = used()
        vm.run("write /home/text two")
        t = time.time()
        second = made(vm)
        check(f"snapshots: another ({time.time() - t:.1f} s)", second == "/snapshots/2030/0301-2", second)
        kb = [float(re.search(r"([\d.]+) MB used", s)[1]) for s in (before, used())]
        check("snapshots: the second takes little room", kb[1] - kb[0] < 1, kb)
        vm.run("rm /home/large")
        vm.run("sync")
        check("snapshots: the earlier text", "one" in vm.run(f"cat {first}/home/text") and "two" in vm.run(f"cat {second}/home/text"))
        out = vm.run(f"python -c \"print(open('{first}/home/large','rb').read() == bytes(range(256)) * 4000)\"")
        check("snapshots: a large file that is deleted", "True" in out, out)
        check("snapshots: a folder", "text" in vm.run(f"ls {first}/home") and "folder  bin/" in vm.run(f"ls {first}"))
        check("snapshots: a program there runs", "Hello, world" in vm.run(f"{first}/bin/hello.py"))
        check("snapshots: not in the way", "snapshots" not in vm.run("ls /") and "0301" in vm.run("ls /snapshots/2030"))
        for line in f"write {first}/home/text x", f"rm {first}/home/text", f"rm {first}", f"mkdir {first}/home/x", f"mv {first} /home/x", f"mv {first}/home/text /home/moved", "mkdir /snapshots/x":
            vm.run(line)
            vm.admin(line) if not line.startswith("rm " + first + "\n") and line != f"rm {first}" else None
        check("snapshots: nothing there can be changed", "one" in vm.run(f"cat {first}/home/text") and vm.run("ls /snapshots").count("folder") == 1, vm.run("ls /snapshots") + vm.run(f"ls {first}/home"))
        out = vm.run(f"cat {first}/admin/password")
        check("snapshots: what is hidden is hidden there", "pbkdf2" not in out, out)
        vm.put("/home/spaces/narrow", "/home/documents: hidden\n")
        out = vm.run("space narrow ls /snapshots")
        check("snapshots: a space doesn't have them", "2030" not in out, out)
        out = vm.run("versions /home/text")
        check("snapshots: the versions of a file", out.count("/home/text") >= 3 and first in out and second in out, out)
        out = vm.run("versions -d /home/text")
        check("snapshots: what has changed", "- one" in out and "+ two" in out, out)
        vm.run("write /home/text three")
        out = vm.run("yesterday -d /home/text")
        check("snapshots: yesterday", second in vm.run("yesterday /home/text") and "- two" in out and "+ three" in out, out)
        out = vm.run("yesterday -c /home/text")
        check("snapshots: brought back", "two" in vm.run("cat /home/text") and "three" in vm.run("cat /snapshots/2030/0301-3/home/text"), out)
        vm.run("yesterday -c /home/large")
        vm.run(f"cp {first}/home/large /home/large")
        vm.admin("snapshot remove 2030/0301-1")
        out = vm.run("snapshot list")
        check("snapshots: removed", "0301-1" not in out and "0301-2" in out, out)
        vm.run("sync")
        off(vm)
        out = tool("check")
        check("snapshots: the tool on this computer", out.returncode == 0 and "all of them whole" in out.stdout, out)
        out = tool("extract", os.path.join(tmp, "out"), "2030/0301-3")
        with open(os.path.join(tmp, "out/home/text")) as f:
            check("snapshots: it gets one", f.read().strip() == "three", out)

        # The next day
        vm = boot("2030-03-02T09:00:00", usual=True)
        time.sleep(2.5)
        out = vm.run("snapshot list")
        check("snapshots: one each day", re.search(r"2030/0302 +2030-03-02 09:0", out) and out.count("2030/") == 3, out)
        check("snapshots: still right after a restart", "two" in vm.run("cat /snapshots/2030/0302/home/text"))

        # Files that are being written when the power goes
        vm.run("sync")
        vm.put("/home/half.py", HALF)
        vm.run("sync")
        vm.send("half.py")
        vm.wait("writing")
        time.sleep(3)                           # it is saved each second
        vm.close()
        vm = boot("2030-03-02T10:00:00", usual=True)
        out = vm.run("cat /home/text") + vm.run(f"python -c \"print(open('/home/large','rb').read() == bytes(range(256)) * 4000)\"")
        check("snapshots: half written files are as they were", "two" in out and "True" in out, out)
        vm.run("snapshot daily off")
        vm.run("sync")
        vm.run("half.py &")
        time.sleep(2)
        check("snapshots: sync saves them as they are", "not saved" not in vm.run("sync"))
        vm.close()
        vm = boot("2030-03-05T10:00:00", usual=True)
        check("snapshots: that was the user's wish", "new new" in vm.run("cat /home/text"))
        time.sleep(2)
        out = vm.run("snapshot list")
        check("snapshots: none each day if not wanted", "0305" not in out and "No snapshot" in out, out)
        off(vm)

        # Damage: the label, the header of the half in use, and something in the middle of its batches
        with open(image, "r+b") as f:
            f.write(b"\xff" * 100)
            size = 0
            for start in 8,:
                f.seek(start * 512)
                size = struct.unpack("<4I", f.read(16))[2]
            for start in 8, 8 + size:
                f.seek((start + 2) * 512 + 70000)
                f.write(b"\xee" * 40)
        vm = boot("2030-03-05T11:00:00", usual=True)
        check("snapshots: a damaged disk is repaired", "is repaired" in vm.boot, vm.boot)
        check("snapshots: with its files", "new new" in vm.run("cat /home/text") and "Hello, world" in vm.run("hello"), vm.boot)
        check("snapshots: and snapshots", "two" in vm.run("cat /snapshots/2030/0302/home/text"))
        out = vm.admin("cat /recovered/report")
        check("snapshots: with a report", "first sector" in out, out)
        check("snapshots: that isn't for all", "first sector" not in vm.run("cat /recovered/report"))
        off(vm)
        vm = boot("2030-03-05T12:00:00", usual=True)
        check("snapshots: then it is whole", "damaged" not in vm.boot, vm.boot)
        off(vm)
        out = tool("check")
        check("snapshots: the tool agrees", out.returncode == 0, out)


if __name__ == "__main__":
    snapshots(sys.argv[1] if len(sys.argv) > 1 else "build/planpi.elf")
