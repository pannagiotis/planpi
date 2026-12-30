"""Virtual desktops, and the keys for windows, in rio and in the desktop."""
import os, re, shutil, sys, time

from desktop import Mouse
from smoke import VM, check

MAKE = r'''import os, sys
from window import change
name, x, y, color = sys.argv[1:]
os.mkdir("/windows/" + name)
change("/windows/" + name, "", title=name, x=x, y=y, width=200, height=100, background=color)
'''
COLORS = {"one": 0xC83C3C, "two": 0x2E9E50, "three": 0x2F6FD0}      # red, green, blue: see desktop.py
PLACES = {"one": (40, 60), "two": (400, 60), "three": (40, 400)}


def desktops(kernel, pictures=None):
    for environment in "desktop", "rio":
        vm = VM(kernel)
        try:
            use(vm, environment, pictures)
        finally:
            vm.close()


def use(vm, environment, pictures):
    rio = environment == "rio"

    def ok(title, *about):
        check(f"desktops, {environment}: {title}", *about)

    def keys(*names):
        vm.keys(*names)
        time.sleep(0.5)

    def shown():
        """The windows that can be seen, by their colors."""
        pixel = m.pixels()[2]
        return " ".join(n for n, (x, y) in PLACES.items() if pixel(x + 100, y + 70) == COLORS[n])

    def contents(name):
        return vm.run(f"cat '/windows/{name}/contents'").replace("\r", "")

    def is_active(name):
        """The active window gets a key that it doesn't use itself."""
        vm.run(f"rm /windows/{name}/events")
        keys("f5")
        return "key " in vm.run(f"cat /windows/{name}/events")

    def picture(name):
        if pictures:
            m.pixels()
            shutil.copy(os.path.join(vm.tmp.name, "screen.ppm"), f"{pictures}/{environment}-{name}.ppm")

    vm.put("/make.py", MAKE)
    vm.run("desktop " + environment)
    time.sleep(2)
    m = Mouse(vm)
    m.move(1000, 740)
    keys("meta_l-h")                                            # the terminal
    for name, color in zip(PLACES, ("red", "green", "blue")):
        vm.run(f"python /make.py {name} {PLACES[name][0]} {PLACES[name][1]} {color}")
    time.sleep(0.6)
    ok("three windows", shown() == "one two three", shown())

    # Another window with the arrows
    ok("the last one is active", is_active("three"))
    keys("meta_l-up")
    ok("Super+Up", is_active("one"))
    keys("meta_l-right")
    ok("Super+Right", is_active("two"))
    keys("meta_l-right")
    ok("Super+Right behind the last one begins again", not is_active("two"))
    keys("meta_l-up" if is_active("three") else "f6")
    keys("meta_l-down")
    ok("Super+Down", is_active("three"))
    keys("meta_l-tab")
    ok("Super+Tab goes to the window before", is_active("one"))
    keys("meta_l-tab")
    ok("and back", is_active("three"))
    vm.mon.sendall(b"sendkey meta_l-tab 600\n")                 # held down: QEMU waits so long after each press and release
    time.sleep(0.9)
    picture("tab")
    time.sleep(2.5)
    keys("meta_l-tab")

    # Desktops
    keys("meta_l-2")
    ok("Super+2 is empty", shown() == "", shown())
    ok("its number is in a file", re.search(r"\n2\r", vm.run("cat /windows/.desktop")))
    vm.run("python /make.py four 300 300 orange")
    time.sleep(0.6)
    ok("a new window is on it", "desktop: 2\n" in contents("four") and m.pixels()[2](400, 370) == 0xE08030, contents("four"))
    ok("and active", is_active("four"))
    picture("second")
    keys("meta_l-1")
    ok("Super+1 is as it was", shown() == "one two three" and m.pixels()[2](400, 370) != 0xE08030, shown())
    ok("one of its windows is active", not is_active("four"))
    keys("meta_l-0")
    ok("Super+0 is the tenth", shown() == "" and re.search(r"\n10\r", vm.run("cat /windows/.desktop")))
    vm.run("write /windows/.desktop 1")
    time.sleep(0.6)
    ok("writing the number goes there", shown() == "one two three", shown())
    keys("meta_l-left", "meta_l-left")
    name = next(n for n in PLACES if is_active(n))
    keys("meta_l-shift-3")
    rest = " ".join(n for n in PLACES if n != name)
    ok("Super+Shift+3 moves the window", shown() == rest and "desktop: 3\n" in contents(name), (name, shown()))
    ok("and stays", re.search(r"\n1\r", vm.run("cat /windows/.desktop")))
    keys("alt-shift", "meta_l-3", "alt-shift")                  # with the Greek layout
    ok("there it is", shown() == name, shown())
    ok("and is active", is_active(name))
    keys("meta_l-shift-1", "meta_l-1")
    ok("and back again", shown() == "one two three" and "desktop:" not in contents(name), contents(name))
    vm.run("python -c \"import window; window.change('/windows/two', desktop=5)\"")
    time.sleep(0.5)
    ok("a line in the file moves it, too", shown() == "one three", shown())
    vm.run("python -c \"import window; window.change('/windows/two', front=1)\"")
    time.sleep(0.6)
    ok("a window that comes to the front brings its desktop", shown() == "two", shown())
    keys("meta_l-shift-1", "meta_l-1")
    keys("meta_l-shift-d")
    ok("Super+Shift+D hides those of this desktop", shown() == "" and "minimized" not in contents("four"), shown())
    keys("meta_l-shift-d")
    ok("and brings them back", shown() == "one two three", shown())
    if not rio:                                                 # the numbers in the bar: 1 and 2
        pixel = m.pixels()[2]
        blue = [x for x in range(700, 1000) if pixel(x, 4) == 0x2F6FD0]
        ok("the number in the bar", len(blue) == 16, blue)
        m.click(blue[0] + 26, 12)
        ok("a click on another one", shown() == "" and m.pixels()[2](400, 370) == 0xE08030, shown())
        m.click(blue[0] + 8, 12)
        ok("and on the first", shown() == "one two three", shown())
        m.move(1000, 740)
    keys("meta_l-2")
    keys("f12")                                                 # the text screen, and back
    time.sleep(1)
    vm.run("desktop")
    time.sleep(2)
    vm.run("rm -r /windows/Terminal")                           # VM.run() has made one
    time.sleep(0.5)
    ok("it is still there after the text screen", m.pixels()[2](400, 370) == 0xE08030)
    keys("meta_l-1")
    ok("so are the others", shown() == "one two three", shown())

    # Size and place
    keys("meta_l-left", "meta_l-up")
    name = next(n for n in PLACES if is_active(n))
    x, y = PLACES[name]
    keys("meta_l-r", "right", "right", "down", "shift-down")
    ok("Super+R: nothing changes before Enter", "width: 200\nheight: 100\n" in contents(name))
    picture("resize")
    keys("ret")
    ok("the arrows make it larger", "width: 248\nheight: 128\n" in contents(name), contents(name))
    ok("its program is told", "resize 248 128" in vm.run(f"cat /windows/{name}/events"))
    keys("meta_l-r", "left", "left", "esc")
    ok("Esc: as it was", "width: 248\nheight: 128\n" in contents(name), contents(name))
    keys("meta_l-m", "right", "down", "down", "ret")
    ok("Super+M moves it", f"x: {x + 24}\ny: {y + 48}\n" in contents(name), contents(name))
    keys("meta_l-m")
    m.move(950, 700)
    m.click(950, 700)
    ok("also with the mouse", f"x: {x - 26}\ny: {y + 8}\n" in contents(name), contents(name))
    m.move(1000, 740)
    keys("meta_l-r")
    m.click(1020, 750)
    ok("and the size", "width: 268\nheight: 138\n" in contents(name), contents(name))
    keys("meta_l-f")
    ok("Super+F fills the screen", "maximized: yes" in contents(name))
    keys("meta_l-m", "esc")
    ok("Esc fills it again", "maximized: yes" in contents(name))
    keys("meta_l-f")
    ok("and back", "maximized" not in contents(name) and "width: 268" in contents(name), contents(name))
    keys("meta_l-h")
    ok("Super+H hides it", "minimized: yes" in contents(name))

    # Opening an application
    before = m.pixels()[2](512, 140)
    keys("meta_l-4", "meta_l-d")
    picture("open")
    ok("Super+D opens a list", m.pixels()[2](512, 140) != before)
    keys("c", "a", "l", "c")
    picture("typed")
    keys("ret")
    time.sleep(1.5)
    ok("a name and Enter start a program", "desktop: 4\n" in contents("Calculator"), contents("Calculator"))
    ok("the keyboard is for it", "desktop.py" in vm.run("ps"))
    keys("alt-shift", "meta_l-d", "p", "a", "i", "n", "t", "ret", "alt-shift")
    time.sleep(1.5)
    ok("also with another alphabet", "Paint" in vm.run("ls /windows"), vm.run("ls /windows"))
    count = vm.run("ls /windows").count("/")
    keys("meta_l-d", "x", "x", "x", "ret", "esc")
    keys("meta_l-d", "esc")
    ok("Esc closes it", vm.run("ls /windows").count("/") == count)
    keys("meta_l-1", "meta_l")
    keys("esc")
    ok("all is fine", "desktop.py" in vm.run("ps") and "Traceback" not in vm.run("ls /"), vm.run("ps"))


if __name__ == "__main__":
    desktops(*sys.argv[1:])
