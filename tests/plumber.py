"""The plumber: what opens for a text, with the menu, the middle button and Ctrl and a click."""
import os, re, shutil, sys, time

import browser as site
from smoke import VM, check
from desktop import Mouse


def plumber(kernel):
    vm = VM(kernel, "128M")
    try:
        use(vm)
    except BaseException:
        if "SHOTS" in os.environ:
            Mouse(vm).pixels()
            shutil.copy(vm.tmp.name + "/screen.ppm", os.environ["SHOTS"] + "/plumber.ppm")
        raise
    finally:
        vm.close()


def use(vm):
    def says(text, *what):
        out = vm.run("plumb -n " + text)
        check("plumb: " + text[:60], "\n" + " ".join(what) + "\r" in out, out)

    out = vm.run("plumb --check")
    check("plumb: the rules are right", "9 rules" in out and "no mistakes" in out, out)
    vm.run("mkdir /home/documents")
    vm.put("/home/documents/notes.txt", "first\nsecond\nthird 2026-12-05\nsee /welcome.txt\n")
    vm.run("cp /home/documents/notes.txt '/home/documents/my letter.txt'")
    vm.run("write /home/documents/a.docx x")
    vm.put("/broken.py", "def f():\n    pass\n\n\nx = 1 / 0\n")
    says("https://example.org/a?b=1.", "/apps/browser.py", "https://example.org/a?b=1")
    says("www.in.gr", "/apps/browser.py", "https://www.in.gr")
    says("/home/documents/a.docx", "/apps/writer.py", "/home/documents/a.docx")
    says("/home/pictures/Sea.jpg", "/apps/pictures.py", "/home/pictures/Sea.jpg")
    says("/home/documents/notes.txt:3", "/apps/editor.py", "/home/documents/notes.txt", "3")
    says("/apps/files.py", "/apps/editor.py", "/apps/files.py")
    says("/lib.", "/apps/files.py", "/lib")
    says("on 2026-12-26, or", "/apps/calendar.py", "2026-12-26")
    out = vm.run("plumb -n nonsense")
    check("plumb: nothing that fits", "no rule" in out, out)

    vm.run("desktop")
    time.sleep(2)
    m = Mouse(vm)
    X, Y = 341, 330 + 24

    def at(column, row):
        return X + column * 8 + 4, Y + row * 16 + 8

    def middle(x, y, button=4):
        m.move(x, y)
        m.command(f"mouse_button {button}")
        m.command("mouse_button 0")
        time.sleep(0.6)

    def until(name, command, pattern, tries=30):
        for _ in range(tries):
            out = vm.run(command)
            if re.search(pattern, out, re.S):
                break
            time.sleep(0.3)
        check("plumber: " + name, re.search(pattern, out, re.S), out)

    def closed(title):
        vm.run(f"rm '/windows/{title}'")
        until(f"{title} is gone", "ls /windows", rf"^(?!.*{title})")

    def shell(command):
        """In the first row, so that it is known where the output is."""
        m.click(860, 342)
        vm.run("clear")
        return vm.run(command)

    shell("/broken.py")
    middle(*at(20, 2))                                          # File "/broken.py", line 5
    until("the middle button on an error", "cat /windows/Editor/status/contents", "line 5, column 1")
    until("in the right file", "cat /windows/Editor/contents", "file: /broken.py")
    shell("echo look at /broken.py:2 there")
    middle(*at(14, 1))
    until("the same window goes to another line", "cat /windows/Editor/status/contents", "line 2, column 1")
    check("plumber: no second one", "Editor 2" not in vm.run("ls /windows"))
    closed("Editor")

    vm.run("cd /home/documents")
    shell("ls")
    row = [line for line in vm.run("ls").replace("\r", "").split("\n")[1:] if line]
    row = next(i for i, line in enumerate(row) if "my letter" in line)
    m.move(*at(12, 1 + row))
    m.command("mouse_button 2")
    m.command("mouse_button 0")
    time.sleep(0.6)
    m.click(at(12, 0)[0] + 20, at(0, 1 + row)[1] + 4 + 12)
    until("Open in the menu, for a name with a space from ls", "cat /windows/Editor/contents", "file: /home/documents/my letter.txt")
    vm.run("cd /")
    px, py = 40 + 2 * 34, 56 + 2 * 30                           # where the desktop puts the third window
    m.move(px + 1 + 4 + (5 + 9) * 8, py + 24 + 38 + 4 + 2 * 16 + 8)
    vm.mon.sendall(b"sendkey ctrl 1500\n")
    time.sleep(0.3)
    m.command("mouse_button 1")
    m.command("mouse_button 0")
    time.sleep(1.5)
    until("Ctrl and a click on a day in the Editor", "cat /windows/Calendar/about/contents", "Saturday 5 December 2026")
    closed("Calendar")
    closed("Editor")

    # a rule of one's own
    vm.put("/more.py", "import planpi\nplanpi.append('/home/settings/plumber', '\\nrule: ticket\\ntext: T-(\\\\d+)\\nopen: /apps/editor.py /home/documents/ticket$1.txt\\n\\nrule: bad\\ntext: (\\nopen: /x\\n')\n")
    vm.run("/more.py")
    out = vm.run("plumb --check")
    check("plumb: finds a mistake", "10 rules" in out and "rule 'bad'" in out, out)
    shell("echo about T-77 only")
    middle(*at(8, 1))
    until("a rule of one's own", "cat /windows/Editor/contents", "file: /home/documents/ticket77.txt")
    closed("Editor")
    shell("echo '$(poweroff);/bin/ls' -n '--help'")
    middle(*at(5, 1))
    time.sleep(1)
    check("plumber: nothing is run", "Terminal/" in vm.run("ls /windows"))

    # web pages: only what may come from anywhere
    address = f"http://10.0.2.2:{site.serve(site.Site)}"
    vm.put("/go.py", "import sys\nfrom window import change\nimport planpi\nchange('/windows/Browser/address', sys.argv[1])\nplanpi.append('/windows/Browser/events', 'enter address\\n')\n")
    vm.put("/limits/apps/browser.py", "read: /lib /home/browser\nwrite: /home/browser\nadd: /home/downloads\nown: /windows\nnetwork: yes\n")
    vm.run("/apps/browser.py start &")
    time.sleep(3)
    b = site.Browser(vm, address)
    m = b.mouse                                                 # only one can know where it is
    b.go("/plumb")
    time.sleep(1)
    middle(*b.find("/welcome.txt"))
    time.sleep(1.5)
    out = vm.run("ls /windows")
    check("plumber: a page can't have a file opened", "Editor" not in out and "Files" not in out, out)
    middle(*b.find("2026-11-03"))
    until("but a day", "cat /windows/Calendar/about/contents", "Tuesday 3 November 2026")
    middle(*b.find("a link"))
    until("the middle button on a link: a new window", "cat '/windows/Browser 2/address/contents'", re.escape(address) + "/second")
    check("plumber: and the page stays", "/plumb" in b.part("address/"), b.part("address/"))
    check("plumber: the system is fine", "desktop.py" in vm.run("ps"))


if __name__ == "__main__":
    plumber(sys.argv[1])
