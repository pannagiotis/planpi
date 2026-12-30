"""What Plan Π starts with: rio, the desktop or the console, and the seconds in which a key chooses."""
import os, re, shutil, subprocess, sys, tempfile, time

from smoke import VM, check
from desktop import Mouse

BACK = 0x777777                                 # rio's grey


def start(kernel):
    with tempfile.TemporaryDirectory() as tmp:
        use(kernel, os.path.join(tmp, "disk.img"))
    notice(kernel)
    ending(kernel)


def use(kernel, image):
    with open(image, "wb") as f:
        f.truncate(64 << 20)

    def boot(title, wanted, keys="", change=None, counts=True, least=0, most=60):
        """change: settings for the next start."""
        began = time.time()
        vm = VM(kernel, "128M", disk=image, start=keys)
        took = time.time() - began
        try:
            check(f"start: {title}: it counts" if counts else f"start: {title}: without counting", ("press 1 rio, 2 desktop, 3 console" in vm.boot) == counts, vm.boot)
            check(f"start: {title}: after {took:.1f} s", least <= took <= most, vm.boot)
            m = Mouse(vm)
            for _ in range(20):
                time.sleep(0.4)
                width, _, look = m.pixels()
                now = "console" if width == 720 else "rio" if look(1000, 5) == BACK else "desktop"
                if now == wanted != "console":
                    break
                if wanted == "console" and _ > 4:
                    break
            check(f"start: {title}: {wanted}", now == wanted, (now, vm.boot))
            if wanted != "console":
                out = vm.run("cat /home/settings/general")
                check(f"start: {title}: no console", "Terminal" not in vm.run("ls /windows"))
                check(f"start: {title}: and the settings say so", f"environment: {wanted}\r" in out, out)
            for name, value in (change or {}).items():
                vm.run(f"python -c \"import settings; settings.change('{name}', '{value}')\"")
            if change:
                vm.send("poweroff")
                check("start: poweroff", vm.p.wait(10) == 0)
            return vm.boot
        finally:
            vm.close()

    out = boot("by itself", "rio", least=4)
    check("start: 4 seconds", re.search("\n4 3 2 1 \r?\n", out), out)
    boot("2", "desktop", "2")
    boot("3", "console", "3")
    boot("Ctrl-C", "console", "\x03")
    boot("Enter, after other keys", "rio", "xyz9\r", {"start": "desktop"})
    boot("the desktop as a setting", "desktop", "\r")
    boot("and another one for once", "rio", "1", {"start": "console", "wait": "1"})
    out = boot("the console, after a second", "console", change={"start": "text", "wait": "0"})
    check("start: 1 second", re.search("\n1 \r?\n", out), out)
    boot("as it was called before", "rio", counts=False, change={"start": "nonsense", "wait": "soon"})
    out = boot("nonsense", "rio", "\r")

    vm = VM(kernel, "128M")
    try:
        vm.run("desktop rio")
        time.sleep(2)
        m = Mouse(vm)
        check("start: desktop rio", m.pixels()[2](1000, 5) == BACK)
        vm.run("desktop desktop")
        time.sleep(2)
        check("start: desktop desktop, while it is shown", m.pixels()[2](1000, 5) != BACK)
        check("start: another word", "Usage: desktop" in vm.run("desktop x"))
        # chosen in the settings
        vm.run("/apps/Settings/general_settings.py &")
        time.sleep(2)
        vm.run("python -c \"import window; window.change('/windows/General settings', x=20, y=40)\"")
        time.sleep(0.8)
        m.click(21 + 348 + 40, 64 + 305 + 12)
        time.sleep(0.4)
        shot(vm, m, "start")
        vm.keys("down", "down", "ret")
        time.sleep(1.5)
        out = vm.run("cat /home/settings/general")
        check("start: a menu in General settings", re.search("\nstart: (desktop|console)\r", out), out)
    finally:
        vm.close()


def notice(kernel):
    """At the first start: this is a test system. Until the user has pressed the button."""
    with tempfile.TemporaryDirectory() as folder:
        disk = folder + "/disk.img"
        with open(disk, "wb") as f:
            f.truncate(64 << 20)
        for title, start, comes, key in (("at the first start, in rio", "1", True, "esc"), ("again, if it was only closed; on the desktop too", "2", True, "ret"),
                                         ("not after \"I understand\"", "1", False, None)):
            vm = VM(kernel, "128M", disk=disk, start=start)
            try:
                time.sleep(4)
                check("start: the notice about the test system comes " * comes + "start: the notice comes " * (not comes) + title, ("A test system" in vm.run("ls /windows")) == comes)
                if key:
                    vm.keys(key)
                    time.sleep(1.5)
                    check("start: its window closes", "A test system" not in vm.run("ls /windows"))
                    check("start: it is remembered only after the button", ("was read on" in vm.run("cat /home/settings/notice")) == (key == "ret"))
                vm.run("sync")
            finally:
                vm.close()
    vm = VM(kernel, "128M", start="3")
    try:
        check("start: the console says it too", "is a test system" in vm.boot, vm.boot)
    finally:
        vm.close()


def ending(kernel):
    """Power off in the menu."""
    def ended(vm, seconds):
        try:
            return vm.p.wait(seconds) == 0
        except subprocess.TimeoutExpired:
            return False

    for environment in "desktop", "rio":
        for what in "nothing", "a program", "a text":
            vm = VM(kernel, "128M", start="")
            try:
                vm.run("desktop " + environment)
                time.sleep(1.5)
                m = Mouse(vm)
                if what != "nothing":
                    vm.run("/apps/calculator.py &" if what == "a program" else "/apps/editor.py /home/a.txt &")
                    time.sleep(2.5)
                if what == "a text":
                    vm.keys("a", "b")
                    time.sleep(0.5)
                m.move(900, 700)
                vm.keys("meta_l", "up")             # the last one
                shot(vm, m, f"off-{environment}-{what[-4:]}")
                vm.keys("ret")
                title = f"start: Power off in {environment} with {what}"
                if what != "a text":
                    check(title, ended(vm, 8))
                    continue
                check(title + ": waits", not ended(vm, 5) and "Editor" in vm.run("ls /windows"))
                places = [int(x) for x in re.findall(r"\nx: (-?\d+)", vm.run("cat '/windows/Editor 2/Save/contents' '/windows/Editor 2/Cancel/contents'"))]
                check(title + ": all three answers can be seen", len(places) == 2 and min(places) > 0, places)
                shot(vm, m, f"asks-{environment}")
                vm.keys("down", "down", "ret")
                check(title + ": Stay", not ended(vm, 2) and "Editor" in vm.run("ls /windows"))
                vm.keys("meta_l", "up", "ret")
                time.sleep(5)
                vm.keys("down", "ret")
                check(title + ": without saving", ended(vm, 5))
            finally:
                vm.close()
    vm = VM(kernel, "128M", start="3")
    try:
        out = vm.run("python -c \"import _screen; _screen.poweroff()\"")
        check("start: other programs can't", "does not own the screen" in out, out)
        out = vm.run("cat /home/browser/settings")
        check("start: the browser's home page", "home: https://lite.duckduckgo.com/lite/" in out, out)
    finally:
        vm.close()


def shot(vm, m, name):
    if "SHOTS" in os.environ:
        m.pixels()
        shutil.copy(vm.tmp.name + "/screen.ppm", f"{os.environ['SHOTS']}/{name}.ppm")


if __name__ == "__main__":
    start(sys.argv[1])
