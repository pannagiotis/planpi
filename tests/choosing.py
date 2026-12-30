"""The window to choose a file in, and the programs that open and save with it. With the mouse where the place matters."""
import os, re, shutil, sys, time

from smoke import VM, check
from desktop import Mouse


def choosing(kernel):
    vm = VM(kernel, "128M")
    try:
        use(vm)
    finally:
        vm.close()


def use(vm):
    def out(command):
        return vm.run(command).encode("latin1", "replace").decode("utf-8", "replace").replace("\r", "").split("\n", 1)[1].rsplit("planpi:", 1)[0]

    def until(what, command, pattern):
        for _ in range(40):
            text = out(command)
            if re.search(pattern, text, re.S):
                break
            time.sleep(0.3)
        check("choosing: " + what, re.search(pattern, text, re.S), text)
        return text

    def part(window, name):
        return out(f"cat '/windows/{window}/{name}/contents'")

    def rows(window="Open"):
        return part(window, "files").partition("\n\n")[2].split("\n")

    def event(window, *lines):
        for line in lines:
            vm.run(f"python -c \"import planpi; planpi.append('/windows/{window}/events', {line!r} + chr(10))\"".replace("'" + line + "'", f"'{line}'"))
            time.sleep(0.5)

    def fill(window, **parts):
        for name, value in parts.items():
            vm.run(f"python -c \"import window; window.change('/windows/{window}/{name}', '{value}')\"")

    def shot(name):
        m.pixels()
        if "SHOTS" in os.environ:
            shutil.copy(vm.tmp.name + "/screen.ppm", f"{os.environ['SHOTS']}/{name}.ppm")

    def write(text):
        vm.keys(*[{" ": "spc", ".": "dot", "/": "slash", "\n": "ret"}.get(c, c) for c in text])

    vm.run("mkdir /home/documents")
    vm.run("mkdir /home/documents/letters")
    vm.run("write /home/documents/b.txt second")
    vm.run("write /home/documents/a.txt first")
    vm.run("write /home/documents/letters/deep.txt found")
    vm.run("write /home/documents/data.bin 12345")
    vm.run("write /home/documents/.hidden x")
    vm.run("desktop")
    time.sleep(1.5)
    m = Mouse(vm)

    # opening, in the Editor
    vm.run("/apps/editor.py &")
    until("the Editor", "ls /windows", "Editor/")
    time.sleep(1)
    vm.keys("ctrl-o")
    until("Open", "ls /windows", "Open/")
    time.sleep(1)
    check("choosing: folders first, then files, nothing hidden", [r.split("\t")[:2] for r in rows()] ==
          [["up", ".."], ["folder", "letters"], ["file", "a.txt"], ["file", "b.txt"], ["file", "data.bin"]], rows())
    check("choosing: the usual folders", re.search("Home\nfolder\tDocuments\nfolder\tPictures\nfolder\tDownloads\nfolder\tEverything$", part("Open", "places").strip()), part("Open", "places"))
    check("choosing: marks the one that is shown", "selected: 1" in part("Open", "places"), part("Open", "places"))
    shot("open")
    vm.keys("l", "ret")
    until("Enter opens a folder", "cat /windows/Open/folder/contents", "/home/documents/letters")
    vm.keys("backspace")
    until("Backspace goes up", "cat /windows/Open/folder/contents", "/home/documents\n?$")
    check("choosing: and selects where it was", "selected: 1" in part("Open", "files"), part("Open", "files"))
    m.click(450, 289)
    until("a click shows the name", "cat /windows/Open/path/contents", "\n\nb.txt")
    m.click(450, 271, times=2)
    until("a double click opens the file", "cat /windows/Editor/text/contents", "1  first")
    check("choosing: and closes the window", "Open/" not in out("ls /windows"))
    vm.keys("ctrl-o")
    until("again", "ls /windows", "Open/")
    time.sleep(0.8)
    event("Open", "head 1 files")
    check("choosing: by size", [r.split("\t")[1] for r in rows()][2:] == ["a.txt", "data.bin", "b.txt"] or [r.split("\t")[1] for r in rows()][2:] == ["data.bin", "a.txt", "b.txt"], rows())
    event("Open", "head 1 files")
    check("choosing: and backwards", rows()[2].split("\t")[1] == "b.txt", rows())
    vm.run("write /home/documents/new.txt later")
    until("sees new files", "cat /windows/Open/files/contents", "new.txt")
    fill("Open", path="nothing.txt")
    event("Open", "click ok")
    until("what isn't there", "cat /windows/Open/wrong/contents", "no such file: nothing.txt")
    fill("Open", folder="/nowhere")
    event("Open", "enter folder")
    until("nor such a folder", "cat /windows/Open/wrong/contents", "no folder /nowhere")
    event("Open", "select 0 places")
    until("another place", "cat /windows/Open/folder/contents", "\n\n/home\n?$")
    event("Open", "select -1 files", "select 99 files", "open 99 files", "select 99 places")
    fill("Open", path="/home/documents/letters/deep.txt")
    event("Open", "enter path")
    until("a typed path", "cat /windows/Editor/text/contents", "1  found")
    vm.keys("ctrl-o")
    until("begins where the file is", "cat /windows/Open/folder/contents", "/home/documents/letters")
    time.sleep(0.5)
    vm.keys("esc")
    until("Esc", "ls /windows", "^(?!.*Open/)")
    check("choosing: changes nothing then", "found" in part("Editor", "text"))

    # saving
    vm.keys("x")
    event("Editor", "click Save as")
    until("Save as", "ls /windows", "Save as/")
    time.sleep(1)
    check("choosing: with the name", part("Save as", "path").endswith("\n\ndeep.txt"), part("Save as", "path"))
    shot("save")
    write("other.txt\n")
    until("what is typed takes its place", "cat /home/documents/letters/other.txt", "^xfound")
    check("choosing: the old one is as it was", out("cat /home/documents/letters/deep.txt").startswith("found"))
    event("Editor", "click Save as")
    until("Save as again", "ls /windows", "Save as/")
    time.sleep(0.8)
    fill("Save as", path="deep.txt")
    event("Save as", "click ok")
    until("asks before it replaces", "cat '/windows/Save as 2/a text/contents'", "letters/deep.txt exists already")
    event("Save as 2", "click Cancel")
    until("Cancel comes back to the window", "ls /windows", "^(?!.*Save as 2)")
    check("choosing: with nothing changed", "Save as/" in out("ls /windows") and out("cat /home/documents/letters/deep.txt").startswith("found"))
    event("Save as", "click new")
    until("New folder", "ls /windows", "New folder/")
    time.sleep(0.5)
    write("made\n")
    until("is made, and shown", "cat '/windows/Save as/folder/contents'", "letters/made")
    check("choosing: the name stays", part("Save as", "path").endswith("\n\ndeep.txt"), part("Save as", "path"))
    event("Save as", "click new")
    until("one more", "ls /windows", "New folder/")
    fill("New folder", field="a/b")
    event("New folder", "enter field")
    until("not with a /", "cat '/windows/Save as/wrong/contents'", "can't have a /")
    fill("Save as", path="/nowhere/x.txt")
    event("Save as", "click ok")
    until("a folder that isn't there", "cat '/windows/Save as/wrong/contents'", "no folder /nowhere")
    fill("Save as", path="deep.txt")
    event("Save as", "click ok")
    until("in the new folder", "cat /home/documents/letters/made/deep.txt", "^xfound")
    event("Editor", "click Save as")
    until("and once more", "ls /windows", "Save as/")
    time.sleep(0.5)
    event("Save as", "click ok")
    until("asks for the same file", "ls /windows", "Save as 2/")
    event("Save as 2", "click Replace")
    until("Replace", "ls /windows", "^(?!.*Save as)")
    check("choosing: only one question", "Editor 2" not in out("ls /windows"))
    vm.run("rm -r /windows/Editor")

    # acme, for a pane without a name
    vm.run("/apps/acme.py /home/documents &")
    until("acme", "ls /windows", "acme/")
    vm.run("python -c \"import window; window.change('/windows/acme', x=74, y=86)\"")
    time.sleep(2)
    m.move(474, 145)
    m.command("mouse_button 4")                     # "New" in the right column, with the middle button
    m.command("mouse_button 0")
    time.sleep(1)
    m.click(600, 260)
    vm.keys("h", "o", "ctrl-s")
    until("Save as in acme", "cat '/windows/Save as/folder/contents'", "\n\n/")
    time.sleep(0.8)
    shot("acme")
    write("/home/documents/acme.txt\n")
    until("acme saves", "cat /home/documents/acme.txt", "^ho")
    vm.run("rm -r /windows/acme")

    # kinds of files, in Writer and Pictures
    vm.run("/apps/writer.py &")
    until("Writer", "ls /windows", "Writer/")
    time.sleep(1.5)
    vm.keys("ctrl-o")
    until("Open in Writer", "ls /windows", "Open/")
    time.sleep(0.8)
    check("choosing: only its files", "data.bin" not in "".join(rows()) and "a.txt" in "".join(rows()) and "letters" in "".join(rows()), rows())
    event("Open", "menu 1 kinds")
    check("choosing: all files", "data.bin" in "".join(rows()) and "All files" in part("Open", "kinds"), rows())
    event("Open", "click cancel")
    vm.keys("h", "i", "ctrl-s")
    until("Save as in Writer", "ls /windows", "Save as/")
    time.sleep(0.8)
    write("mine\n")
    until("has the ending", "ls /home/documents", "mine.docx")
    vm.run("rm -r /windows/Writer")
    vm.run("/apps/pictures.py &")
    until("Pictures", "cat '/windows/Open a picture/files/contents'", "Sea.jpg")
    time.sleep(0.5)
    shot("picture")
    fill("Open a picture", path="Sea.jpg")
    event("Open a picture", "click ok")
    until("shows it", "ls /windows", "Sea.jpg/")
    time.sleep(1)
    event("Sea.jpg", "click open")
    until("Open", "ls /windows", "Open a picture/")
    event("Open a picture", "click cancel")
    until("closed", "ls /windows", "^(?!.*Open a)")
    shot("shown")
    check("choosing: Pictures stays", "Sea.jpg/" in out("ls /windows") and "Traceback" not in "\n".join(vm.text(r) for r in range(1, 25)))

    # Paint
    vm.run("/apps/paint.py &")
    until("Paint", "ls /windows", "Paint/")
    vm.run("python -c \"import window; window.change('/windows/Paint', x=20, y=40)\"")
    time.sleep(1)
    m.click(20 + 1 + 20, 40 + 24 + 8 + 30 + 13)     # red
    m.drag((100, 100), (200, 150), (300, 100))
    time.sleep(1)
    shot("paint")
    vm.keys("ctrl-s")
    until("Paint saves", "ls /windows", "Save as/")
    time.sleep(0.8)
    shot("paint-save")
    fill("Save as", path="/home/documents/line.jpg")
    event("Save as", "click ok")
    until("only as PNG", "cat '/windows/Paint 2/a text/contents'", "end with .png")
    event("Paint 2", "click OK")
    until("and asks again", "ls /windows", "Save as/")
    time.sleep(0.8)
    fill("Save as", path="/home/documents/line")
    event("Save as", "click ok")
    until("with its ending", "cat /windows/Paint/contents", "title: Paint: line.png")
    vm.put("/look.py", """import _image
d = open('/home/documents/line.png', 'rb').read()
p = _image.ppm(d, 400, 310, 0)
at = len(p) - 400 * 310 * 3
print(_image.size(d), list(p[at + ((125 - 72) * 400 + 150 - 73) * 3:][:3]), list(p[-3:]))
""")
    seen = out("python /look.py")
    check("choosing: a picture that others can read", "(400, 310, 'png') [200, 60, 60] [255, 255, 255]" in seen, seen)
    event("Paint", "click clear")
    time.sleep(1)
    check("choosing: New doesn't ask after that", "Paint 2" not in out("ls /windows") and "title: Paint\n" in out("cat /windows/Paint/contents"), out("cat /windows/Paint/contents"))
    m.drag((100, 200), (200, 250))
    time.sleep(0.5)
    event("Paint", "close")
    until("closing asks", "cat '/windows/Paint 2/a text/contents'", "Save the changes to the new picture")
    event("Paint 2", "click Cancel")
    time.sleep(0.5)
    check("choosing: Cancel stays", "Paint/" in out("ls /windows"))
    event("Paint", "close")
    until("asks once more", "ls /windows", "Paint 2/")
    event("Paint 2", "click Save")
    until("Save", "ls /windows", "Save as/")
    time.sleep(0.8)
    fill("Save as", path="/home/documents/second.png")
    event("Save as", "click ok")
    until("saves and closes", "ls /windows", "^(?!.*Paint)")
    check("choosing: both are there", "second.png" in out("ls /home/documents") and "line.png" in out("ls /home/documents"))


if __name__ == "__main__":
    choosing(sys.argv[1])
