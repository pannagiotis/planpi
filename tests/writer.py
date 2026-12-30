"""Sizes of the screen, wallpapers, Alt+F4, and the Writer program, used with the mouse and keyboard."""
import re, sys, time

from desktop import Mouse
from smoke import VM, check

KEYS = {" ": "spc", ".": "dot", ",": "comma", "-": "minus", "\n": "ret", "*": "shift-8", "/": "slash"}


def writer(kernel):
    vm = VM(kernel, "128M")
    try:
        use(vm)
    finally:
        vm.close()


def use(vm):
    def text(path):
        out = vm.run(f"cat {path}").encode("latin1").decode("utf8", "replace").replace("\r", "")
        return out.split("\n", 1)[1].rpartition("planpi:")[0]

    def until(what, seconds=15):
        """Waits until what() is true, and returns it."""
        end = time.time() + seconds
        while not (r := what()) and time.time() < end:
            time.sleep(0.3)
        return r

    def write(s):
        vm.keys(*[KEYS.get(c, "shift-" + c.lower() if c.isupper() else c) for c in s])

    def setting(name, value):
        vm.run(f"python -c \"import settings; settings.change('{name}', '{value}')\"")

    # ---- the screen ----
    vm.run("desktop")
    time.sleep(1.5)
    m = Mouse(vm)
    m.move(100, 600)
    m.command("mouse_button 2")
    m.command("mouse_button 0")
    time.sleep(0.5)
    m.click(120, 600 + 4 + 12)
    check("wallpaper: right button on the desktop", until(lambda: "Background" in vm.run("ls /windows")))
    until(lambda: "picture 4" in vm.run("ls /windows/Background"), 30)
    vm.keys("alt-f4")
    until(lambda: "Background" not in vm.run("ls /windows"))
    vm.run("/apps/Settings/general_settings.py &")
    until(lambda: "file" in vm.run("ls '/windows/General settings'"))
    time.sleep(1)
    m.click(221 + 330 + 40, 44 + 24 + 268)          # the size of the screen: a menu
    m.click(221 + 330 + 40, 44 + 24 + 283 + 4 + 3 * 24 + 12)
    until(lambda: m.pixels()[0] == 1280)
    width, height, _ = m.pixels()
    check("screen: another size, from a menu", (width, height) == (1280, 720) and "screen: 1280x720" in text("/home/settings/general"), (width, height))
    vm.keys("meta_l-up")                            # Settings can't be maximized
    vm.keys("alt-f4")
    check("desktop: Alt+F4", until(lambda: "settings" not in vm.run("ls /windows")))
    vm.run("/apps/editor.py /home/settings/general &")
    until(lambda: "Editor" in vm.run("ls /windows"))
    time.sleep(1)
    vm.keys("meta_l-up")
    check("screen: a window as large as it", until(lambda: "inside: 1278 669" in text("/windows/Editor/contents")), text("/windows/Editor/contents"))
    setting("screen", "800x600")
    check("screen: smaller, and the window with it", until(lambda: "inside: 798 549" in text("/windows/Editor/contents")) and m.pixels()[:2] == (800, 600), text("/windows/Editor/contents"))
    check("screen: the program knows", until(lambda: len(text("/windows/Editor/text/contents").split("\n\n", 1)[1].split("\n")) >= 16))
    vm.keys("alt-f4")
    vm.run("mkdir /windows/large")
    vm.run("write /windows/large/contents width: 1900")
    check("screen: no window is larger", until(lambda: "width: 798" in text("/windows/large/contents")), text("/windows/large/contents"))
    vm.run("rm /windows/large")
    for wrong in "99999x99999", "0x0", "x", "801x600", "\u03b1":
        setting("screen", wrong)
    time.sleep(1)
    check("screen: sizes that can't be", m.pixels()[:2] in ((800, 600), (1024, 768)) and "desktop" in vm.run("ps"), m.pixels()[:2])
    setting("screen", "1920x1080")
    setting("wallpaper", "/home/pictures/Night.jpg")
    until(lambda: m.pixels()[0] == 1920)
    time.sleep(2)
    _, _, pixel = m.pixels()
    colors = {pixel(x, 60) for x in range(0, 1900, 50)}
    check("screen: 1920 x 1080 with a picture", len(colors) > 10, colors)
    setting("screen", "1024x768")
    vm.run("write /bad.jpg no picture")
    for wrong in "/bad.jpg", "/nothing.png", "/home/pictures":
        setting("wallpaper", wrong)
        time.sleep(0.5)
    check("wallpaper: files that aren't pictures", "desktop" in vm.run("ps"))
    vm.run("/apps/Settings/background.py &")
    until(lambda: "picture 4" in vm.run("ls /windows/Background"), 30)
    vm.run("python -c \"import window; window.change('/windows/Background', x=50, y=50)\"")
    time.sleep(1)
    m.click(50 + 1 + 12 + 172 + 60, 50 + 24 + 114 + 50)
    check("wallpaper: chosen with the mouse", until(lambda: "wallpaper: /home/pictures/Mountains.jpg" in text("/home/settings/general")), text("/home/settings/general"))
    vm.keys("alt-f4")
    time.sleep(1)

    # ---- Writer ----
    vm.run("/apps/writer.py &")
    until(lambda: "cursor" in text("/windows/Writer/text/contents"))
    time.sleep(1)
    page = lambda: text("/windows/Writer/text/contents")
    write("Title\nSome ")
    vm.keys("ctrl-b")
    write("bold")
    vm.keys("ctrl-b", "ctrl-i")
    write(" slanted")
    vm.keys("ctrl-i")
    write(" words\n- one\ntwo\n\nend")
    until(lambda: "end" in page())
    out = page()
    check("writer: bold and italic", re.search(r"sans-bold #000000 bold\n.*sans-italic #000000  slanted\n", out), out)
    check("writer: a list", out.count("\u2022") == 2 and re.search(r"#000000 two\n", out), out)
    vm.keys("ctrl-home")
    m.click(61 + 60, 40 + 24 + 52)                  # the styles
    m.click(61 + 60, 40 + 24 + 66 + 4 + 24 + 12)
    check("writer: a style from a menu", until(lambda: re.search(r"^text \d+ \d+ 347 sans-bold #000000 Title$", page(), re.M)), page())
    before = page()
    vm.keys("ctrl-z")
    check("writer: undo", until(lambda: "347 sans-bold" not in page()))
    vm.keys("ctrl-y")
    check("writer: redo", until(lambda: "347 sans-bold" in page()))
    vm.keys("ctrl-end", "shift-home", "ctrl-c", "end", "ctrl-v")
    check("writer: copy and paste", until(lambda: "endend" in page()) and text("/clipboard").strip() == "end", page())
    vm.keys("ret")
    m.click(61 + 528, 40 + 24 + 20)                 # Picture
    until(lambda: "picture 4" in vm.run("ls '/windows/Insert a picture'"), 30)
    time.sleep(1)
    m.click(598, 281)
    check("writer: a picture", until(lambda: re.search(r"^picture 139 \d+ 602 338 1.ppm$", page(), re.M)), page())
    top = int(re.search(r"^picture 139 (\d+)", page(), re.M)[1]) + 40 + 24 + 72
    m.click(61 + 139 + 300, top + 100)
    until(lambda: "Half of the page" in page())
    m.drag((61 + 139 + 602, top + 338), (61 + 139 + 420, top + 200), (61 + 139 + 400, top + 200))
    check("writer: a smaller picture, with the mouse", until(lambda: re.search(r"^picture 139 \d+ (39\d|40\d) 22\d 2.ppm$", page(), re.M)), page())
    small = re.search(r"^picture 139 \d+ (\d+ \d+) ", page(), re.M)[1]
    vm.keys("ctrl-c", "ctrl-end", "ctrl-v")
    check("writer: copies a picture", until(lambda: page().count(" " + small + " 2.ppm") == 2), page())
    vm.keys("ctrl-z")
    until(lambda: page().count("2.ppm") == 1)
    vm.keys("ctrl-s")
    until(lambda: "Save as" in vm.run("ls /windows"))
    time.sleep(0.5)
    vm.keys("ctrl-a")
    write("/a.docx\n")
    check("writer: saves", until(lambda: "a.docx - Writer" in text("/windows/Writer/contents")) and "docx" in vm.run("ls /"), text("/windows/Writer/contents"))
    vm.keys("alt-f4")
    check("writer: Alt+F4 closes it when everything is saved", until(lambda: "Writer" not in vm.run("ls /windows")))
    vm.run("/apps/writer.py /a.docx &")
    check("writer: opens it again", until(lambda: "endend" in page() and "347 sans-bold #000000 Title" in page() and "sans-italic #000000  slanted" in page() and f" {small} 1.ppm" in page()), page())
    write("x")
    time.sleep(0.5)
    vm.keys("alt-f4")
    check("writer: asks before it closes", until(lambda: "Save the changes to a.docx?" in vm.run("cat '/windows/Writer 2/a text/contents'")))
    vm.keys("alt-f4")
    time.sleep(1)
    check("writer: and stays", "text" in vm.run("ls /windows/Writer") and "writer" in vm.run("ps"))
    vm.run("write /b.docx this is not a document, but a text")
    vm.run("/apps/writer.py /b.docx &")
    check("writer: a text with a wrong name", until(lambda: "this is not a document" in vm.run("cat '/windows/Writer 2/text/contents'")))


if __name__ == "__main__":
    writer(sys.argv[1])
