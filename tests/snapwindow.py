"""The window for snapshots, and "Earlier versions" in Files."""
import os, re, shutil, sys, tempfile, time

from desktop import Mouse
from smoke import VM, check


def snapwindow(kernel):
    with tempfile.TemporaryDirectory() as tmp:
        disk = tmp + "/disk.img"
        with open(disk, "wb") as f:
            f.truncate(64 << 20)
        vm = VM(kernel, extra=("-drive", f"file={disk},format=raw,if=ide"))
        try:
            use(vm)
        finally:
            vm.close()
    days(kernel)


def days(kernel):
    """On several days, by the clock of the machine."""
    with tempfile.TemporaryDirectory() as tmp:
        disk = tmp + "/disk.img"
        with open(disk, "wb") as f:
            f.truncate(64 << 20)
        for day in "05", "07", "08", "12":
            vm = VM(kernel, extra=("-drive", f"file={disk},format=raw,if=ide", "-rtc", f"base=2026-06-{day}T10:00:00"))
            try:
                vm.run(f"write /home/day {day}")
                vm.run("snapshot")
                vm.run("sync")
                if day == "12":
                    vm.put("/do.py", "import snapshot_files as s\nprint('DAYS', *[(s.days_back(n) or ' ' * 16 + 'none')[16:20] for n in (0, 1, 4, 5, 6, 7, 8)])\n")
                    out = vm.run("/do.py")
                    check("snapshots window: the right day", "DAYS 0612 0608 0608 0607 0605 0605 none" in out, out)
            finally:
                vm.close()


def use(vm):
    def event(window, line):
        vm.put("/do.py", f"import planpi\nplanpi.append({'/windows/' + window + '/events'!r}, {line + chr(10)!r})\n")
        vm.run("/do.py")

    def until(title, command, pattern, seconds=20):
        end = time.time() + seconds
        while not re.search(pattern, out := vm.run(command), re.S):
            if time.time() > end:
                check("snapshots window: " + title, False, out)
            time.sleep(0.3)
        check("snapshots window: " + title, True)
        return out

    def shot(name):
        m.pixels()
        if "SHOTS" in os.environ:
            shutil.copy(vm.tmp.name + "/screen.ppm", f"{os.environ['SHOTS']}/{name}.ppm")

    vm.run("mkdir /home/documents")
    vm.run("write /home/documents/letter.txt the first letter")
    vm.run("snapshot")
    vm.run("write /home/documents/letter.txt the second one")
    vm.run("desktop")
    m = Mouse(vm)
    time.sleep(2)
    vm.run("/apps/snapshots.py &")
    until("lists them", "cat /windows/Snapshots/list/contents", r"\d{4}/\d{4}-1")
    event("Snapshots", "click now")
    until("makes one", "cat /windows/Snapshots/list/contents", r"\d{4}/\d{4}-2")
    event("Snapshots", "click daily")
    until("each day or not", "cat /home/settings/general", "snapshots: off")
    event("Snapshots", "click daily")
    until("and again", "cat /home/settings/general", "snapshots: daily")
    time.sleep(1)
    shot("snapshots")
    event("Snapshots", "open 1 list")
    until("shows the files", "ls /windows", "Files|2026|20\\d\\d|-1")
    event("Snapshots", "close")

    vm.run("/apps/files.py /home/documents &")
    vm.put("/do.py", """import os, time, planpi
from window import change, parse
for _ in range(100):
    for w in os.listdir("/windows"):
        for p in os.listdir("/windows/" + w):
            path = f"/windows/{w}/{p}"
            if not os.path.isdir(path):
                continue
            properties, text = parse(open(path + "/contents").read())
            if properties.get("kind") == "list" and "letter.txt" in text and "menu" in properties:
                at = next(i for i, line in enumerate(text.split("\\n")) if "letter.txt" in line)
                change(path, selected=str(at))
                menu = [m.strip() for m in properties["menu"].split("|")]
                planpi.append(f"/windows/{w}/events", f"menu {menu.index('Earlier versions')} {p}\\n")
                raise SystemExit
    time.sleep(0.1)
print("Traceback: no such list")
""")
    out = vm.run("/do.py")
    check("snapshots window: (the menu)", "Traceback" not in out, out)
    out = until("its earlier versions", "ls /windows", r"Earlier letter.txt|Earlier: letter.txt")
    name = re.search(r"Earlier:? letter.txt", out)[0]
    out = until("only those that differ", f"cat '/windows/{name}/list/contents'", r"\n\r?\n[^\n]+\n[^\n]+(\r?\n)?planpi")
    time.sleep(1)
    shot("versions")
    vm.put("/do.py", f"from window import change\nchange({f'/windows/{name}/list'!r}, selected='1')\n")
    vm.run("/do.py")
    event(name, "click back")
    until("asks first", "cat '/windows/Snapshots/a text/contents'", "Bring back")
    time.sleep(1)
    shot("asks")
    event("Snapshots", "click Bring back")
    until("brings it back", "cat /home/documents/letter.txt", "the first letter")
    until("and says where the other one is", f"cat '/windows/{name}/status/contents'", r"Done.*/snapshots/")


    # a folder, some days back
    vm.run("mkdir /home/old"); vm.run("write /home/old/a one"); vm.run("write /home/old/b one")
    vm.run("snapshot")
    vm.run("write /home/old/a two"); vm.run("rm /home/old/b"); vm.run("write /home/old/c new")
    vm.run("rm -r /windows/Files")
    vm.run("/apps/files.py /home/old &")
    until("the folder now", "cat /windows/Files/contents", "title: Files: /home/old\\r")
    now = "import snapshot_files as s; print(s.days_back(0) == s.every()[-1], s.days_back(1))"
    out = vm.run(f"python -c '{now}'")
    check("snapshots window: today's, and none from yesterday", "True None" in out, out)

    def answer(text):
        vm.put("/do.py", f"import planpi\nfrom window import change\nW = '/windows/Days back'\nchange(W + '/field', {text!r})\nplanpi.append(W + '/events', 'click Go\\n')\n")
        out = vm.run("/do.py")
        check("snapshots window: (an answer)", "Traceback" not in out, out)

    event("Files", "click Days back")
    until("asks how many days", "cat '/windows/Days back/a text/contents'", "/home/old.*How many days")
    time.sleep(1)
    shot("daysback")
    answer("some")
    until("only a number", "cat '/windows/Days back/a text/contents'", "such as 7")
    answer("3")
    until("none that old: the oldest one, where this folder isn't", "cat '/windows/Days back/a text/contents'", "isn't in the snapshot")
    event("Days back", "click OK")
    time.sleep(1)
    vm.put("/do.py", "import snapshot_files as s, os\nprint('PATH', s.every()[-1] + '/home/old')\n")
    there = re.search(r"PATH (/\S+)", vm.run("/do.py"))[1]
    vm.put("/do.py", f"import planpi\nfrom window import change\nchange('/windows/Files/path', {there!r})\nplanpi.append('/windows/Files/events', 'enter path\\n')\n")
    vm.run("/do.py")
    until("the title says when", "cat /windows/Files/contents", r"title: Files: /home/old, as it was \d{4}-")
    event("Files", "menu 13 list")
    until("brings back", "cat '/windows/Bring back/a text/contents'", "/home/old")
    event("Bring back", "click Bring back")
    until("what was deleted", "cat /home/old/b", "\none")
    until("what was changed", "cat /home/old/a", "\none")
    check("snapshots window: what is new stays", "new" in vm.run("cat /home/old/c"))
    time.sleep(1)
    shot("past")
    event("Files", "click Days back")
    until("asks again", "ls /windows", "Days back")
    answer("0")
    until("and now", "cat /windows/Files/contents", "title: Files: /home/old\\r")


if __name__ == "__main__":
    snapwindow(sys.argv[1])
