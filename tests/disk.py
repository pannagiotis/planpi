"""Files that survive a restart: in QEMU, with a disk image."""
import os, re, struct, subprocess, sys, tempfile, time, zlib

from smoke import VM, check

TOOL = os.path.join(os.path.dirname(__file__), "..", "tools", "disk.py")


def old_image(path, size, files, version=1):
    """A disk as versions until 0.47 made it: both halves take all of it, and names have 64 bytes. 2: as 0.48 did, with large files
    in blocks behind them. files: {path: data, or None for a folder}"""
    half, ids, data, blocks = (size // 512 - 8) // 2 if version == 1 else 16 * 2048, {"": 0}, b"", []
    for name, content in files.items():
        ids[name] = len(ids)
        folder, _, last = name.rpartition("/")
        if version == 2:
            kind, name = 2 if content is None else 1, last.encode()
            if content and len(content) > 65536:
                kind, pieces = 4, [content[i:i + 32768].ljust(32768, b"\0") for i in range(0, len(content), 32768)]
                content = struct.pack("<I", len(content)) + b"".join(struct.pack("<II", len(blocks) + i + 1, zlib.crc32(p)) for i, p in enumerate(pieces))
                blocks += pieces
            data += struct.pack("<6I", ids[folder + '/' + last], ids[folder], kind, len(content or b""), 1700000000, len(name)) + name + bytes(-len(name) % 4) + (content or b"")
            data += bytes(-len(data) % 4)
            continue
        data += struct.pack("<5I64s", ids[name], ids[folder], 2 if content is None else 1, len(content or b""), 1700000000, last.encode()) + (content or b"")
        data += bytes(-len(data) % 4)
    def signed(b): return b + struct.pack("<I", zlib.crc32(b))
    with open(path, "wb") as f:
        f.truncate(size)
        f.write(b"planpi disk %d\n%d" % (version, half))
        f.seek(8 * 512)
        f.write(signed(struct.pack("<3I", 0x464C4148 if version == 1 else 0x32464C48, 5, half)))
        f.seek(9 * 512)
        f.write(signed(struct.pack("<5I", 0x48435442, 5, 1, len(data), zlib.crc32(data))))
        f.seek(10 * 512)
        f.write(data)
        f.seek((8 + 2 * half) * 512)
        f.write(b"".join(blocks))


def large_files(kernel, tmp):
    """Contents that are on the disk, in blocks; and disks of earlier versions."""
    image = os.path.join(tmp, "large.img")
    def tool(what): return subprocess.run([sys.executable, TOOL, image, what], capture_output=True, text=True)
    old = {"/home": None, "/home/one.txt": b"from before", "/home/large": bytes(range(256)) * 2000, "/home/folder": None, "/home/folder/" + "x" * 63: b"long"}

    for version, grown in (2, False), (1, False), (1, True):
        old_image(image, 64 << 20, old, version)
        check("disk: the tool reads the old kind", "one.txt" in tool("list").stdout and "512000  /home/large" in tool("list").stdout, tool("list"))
        if grown:
            os.truncate(image, 256 << 20)
        vm = VM(kernel, "64M", disk=image)
        try:
            vm.put("/home/look.py", "import os\nprint(open('/home/one.txt').read(), open('/home/large', 'rb').read() == bytes(range(256)) * 2000, open('/home/folder/' + 'x' * 63).read(), os.statvfs('/')[2] // 1024)\n")
            out = vm.run("python /home/look.py")
            check(f"disk: an old one is read{', and has more room when it was made larger' if grown else ''}", "from before True long" in out and (version == 2 or (int(out.split("long ")[1].split()[0]) > 100) == grown), out)
            vm.run("write /home/new.txt new")
            vm.run("sync")
        finally:
            vm.close()                          # without a word
        with open(image, "rb") as f:
            check("disk: and is of the new kind then", f.read(14) == b"planpi disk 3\n")
        vm = VM(kernel, "64M", disk=image)
        try:
            out = vm.run("python /home/look.py") + vm.run("cat /home/new.txt")
            check("disk: with all that was there", "from before True long" in out and "\nnew" in out, out)
        finally:
            vm.close()
        check("disk: whole", "whole" in tool("check").stdout, tool("check"))

    vm = VM(kernel, "64M", disk=image)
    try:
        vm.put("/home/make.py", """
import os, planpi, time
b = bytes([i * 7 % 256 for i in range(65537)]) * 16
def piece(i): return b[i * 1000:] + b[:i * 1000]
with open('/home/huge', 'wb') as f:
    for i in range(100): f.write(piece(i))
planpi.sync()
with open('/home/huge', 'r+b') as f:
    f.seek(len(b) * 37 + 5); f.write(b'here')
    f.seek(len(b) * 37)
    x = f.read(12)
    f.truncate(len(b) * 75 + 10)
    f.seek(len(b) * 80); f.write(b'end')
with open('/home/huge', 'ab') as f: f.write(b'!')
print('MADE', x[5:9] == b'here', os.stat('/home/huge').st_size == len(b) * 80 + 4)
name = 'ω' * 127
open('/home/' + name, 'w').write('long name')
try: open('/home/' + name + 'xx', 'w'); print('too long?')
except OSError as e: print('REFUSED')
path = '/home/deep'
for i in range(480): path += '/d'; os.makedirs(path)
open(path + '/f', 'w').write('at the end')
os.rename('/home/deep', '/home/deeper')
print('DEEP', open('/home/deeper' + path[10:] + '/f').read())
planpi.sync()
""")
        vm.put("/home/see.py", """
import os
b = bytes([i * 7 % 256 for i in range(65537)]) * 16
def piece(i): return b[i * 1000:] + b[:i * 1000]
good = 0
with open('/home/huge', 'rb') as f:
    for i in range(80):
        x = f.read(len(b)); y = piece(i) if i < 75 else piece(75)[:10] + bytes(len(b) - 10) if i == 75 else bytes(len(b))
        if i == 37: y = y[:5] + b'here' + y[9:]
        good += x == y
    print('SEEN', good, f.read())
print(open('/home/' + 'ω' * 127).read(), open('/home/deeper' + '/d' * 480 + '/f').read())
""")
        out = vm.run("python /home/make.py")
        check("disk: a file larger than the memory, changed in the middle, cut and continued", "MADE True True" in out, out)
        check("disk: names of 254 bytes, not of 256", "REFUSED" in out and "too long?" not in out, out)
        check("disk: folders 480 deep", "DEEP at the end" in out, out)
        out = vm.run("df")
        check("disk: df knows, and that what was skipped takes no room", re.search(r"[78]\d\.\d MB used", out), out)
        vm.put("/home/going.py", "b = b'z' * 1000000\nf = open('/home/going', 'wb')\nwhile True: f.write(b)\n")
        vm.send("python /home/going.py")
        time.sleep(3)
    finally:
        vm.close()                              # in the middle of writing
    check("disk: whole after the power went while a large file was written", "whole" in tool("check").stdout, tool("check"))
    vm = VM(kernel, "64M", disk=image)
    try:
        out = vm.run("python /home/see.py")
        check("disk: all of the large file is there, after a restart", "SEEN 80 b'end!'" in out and "long name at the end" in out, out)
        out = vm.run("ls /home")
        check("disk: and what was written until then of the other", re.search(r"\d{7,}  going", out), out)
        vm.put("/home/full.py", """
import os, planpi
os.remove('/home/going')
b, n = b'f' * 1000000, 0
try:
    with open('/home/full', 'wb') as f:
        while True: f.write(b); n += 1
except OSError as e: print('FULL', e.errno, n > 10)
open('/home/small', 'w').write('still room for small ones')
os.remove('/home/full')
with open('/home/full', 'wb') as f:
    for i in range(n - 5): f.write(b)
print('AGAIN', os.stat('/home/full').st_size == (n - 5) * 1000000, open('/home/small').read())
os.remove('/home/full')
planpi.sync()
""")
        vm.send("python /home/full.py")
        out = vm.wait("still room", 120) + vm.prompt()
        check("disk: full, and what was deleted can be used again at once", "FULL 28 True" in out and "AGAIN True" in out, out)
        vm.run("sync")
        vm.send("poweroff")
        vm.p.wait(20)
    finally:
        vm.close()
    # One byte of a block changes: that is noticed.
    with open(image, "r+b") as f:
        place = f.read().find(bytes(i * 7 % 256 for i in range(1000, 1200)))
        f.seek(place)
        f.write(b"?")
    check("disk: the tool finds a damaged file", tool("check").stdout == "damaged: /home/huge\n", tool("check"))
    vm = VM(kernel, "64M", disk=image)
    try:
        out = vm.run("python /home/see.py") + vm.run("cat /home/small")
        check("disk: Plan Π gives an error instead of wrong bytes, and all others are fine", re.search("Errno 5|EIO", out) and "still room" in out, out)
    finally:
        vm.close()


def main(kernel):
    with tempfile.TemporaryDirectory() as tmp:
        use(kernel, tmp)
    with tempfile.TemporaryDirectory() as tmp:
        large_files(kernel, tmp)


def use(kernel, tmp):
    image = os.path.join(tmp, "disk.img")

    def new(size, content=b""):
        with open(image, "wb") as f:
            f.write(content)
            f.truncate(size)

    class Boot:
        """A machine with the disk; without poweroff it just disappears, as when its window is closed."""
        def __init__(self, mem="64M"): self.mem = mem
        def __enter__(self):
            self.vm = VM(kernel, self.mem, disk=image)
            return self.vm
        def __exit__(self, *_): self.vm.close()

    def off(vm):
        vm.send("poweroff")
        check("disk: poweroff", vm.p.wait(10) == 0)

    # Settings were the file /home/settings before 0.24
    new(64 << 20)
    with Boot() as vm:
        vm.run("rm /home/settings")
        vm.put("/home/settings", "# mine\nkeyboard: gr us\naccent: #123456\n")
        vm.put("/plumber", "rule: mine\ntext: x\nopen: /x\n")
        vm.run("mv /home/settings /settings")
        vm.put("/old.py", "t = open('/.system').read()\nopen('/.system', 'w').write(''.join(l + '\\n' for l in t.split('\\n') if l and 'everyone' not in l))\n")
        vm.admin("/old.py")
        off(vm)
    with Boot() as vm:
        out = vm.run("python -c \"print(open('/home/settings/general').read(), open('/home/settings/plumber').read())\"")
        check("disk: old settings are moved", "# mine" in out and "#123456" in out and "rule: mine" in out, out)
        check("disk: and used", "* gr" in vm.run("layout"), vm.run("layout"))
        check("disk: only there", "plumber" not in vm.run("ls /") and "folder  settings/" in vm.run("ls /home"), vm.run("ls /") + vm.run("ls /home"))
        off(vm)
    new(64 << 20)
    with Boot() as vm:
        check("disk: an empty one is accepted", "no disk" not in vm.boot)
        vm.run("mkdir /home")
        vm.run("write /home/a.txt first")
        vm.put("/make.py", "import os\nos.makedirs('/home/deep/er')\nopen('/home/big', 'wb').write(bytes(range(256)) * 8000)\n"
                           "open('/home/deep/er/é ü.txt', 'w').write('ünï')\nopen('/home/empty', 'w').close()\nos.rename('/home/a.txt', '/home/b.txt')")
        vm.run("python /make.py")
        vm.run("write /bin/hello.py print('my own hello')")
        vm.run("rm /bin/guess.py")
        vm.run("mkdir /windows")
        vm.run("mkdir /windows/note")
        vm.run("write /windows/note/contents Still here")
        vm.run("/apps/calculator.py &")
        vm.put("/ask.py", "import time\nfrom window import Window\nw = Window('Ask')\nw.add('field', 'word', secret='yes')\n"
                          "for i in range(1, 9):\n    w['word'].text = '-'.join(['very', 'secret', 'word'])[:i * 2]\n    time.sleep(0.3)\n"
                          "w['word'].text = '-'.join(['very', 'secret', 'word'])\ntime.sleep(60)\n")
        vm.run("python /ask.py &")
        time.sleep(5)
        check("disk: a password is typed", "very-secret-word" in vm.run("cat /windows/Ask/word/contents"))
        time.sleep(1)
        vm.run("sync")
        check("disk: the status bar says so", "files saved" in vm.text(0) or time.sleep(1.2) or "files saved" in vm.text(0), vm.text(0))
        off(vm)
    with open(image, "rb") as f:
        data = f.read()
    check("disk: nothing of what was typed in a program's window", b"very-sec" not in data and b"secret: yes" not in data and b"Still here" in data)
    # A disk of an earlier version, whose label has another name
    with open(image, "r+b") as f:
        label = f.read(512)
        size = label.split(b"\n")[1]
        f.seek(0)
        f.write((b"Earlier disk 1\n" + size)[:512].ljust(512, b"\0"))
    listing = subprocess.run([sys.executable, TOOL, image, "list"], capture_output=True, text=True)
    check("disk: tools/disk.py lists the files", "/home/deep/er/é ü.txt" in listing.stdout, listing)
    subprocess.run([sys.executable, TOOL, image, "extract", tmp + "/out"], check=True, capture_output=True)
    check("disk: tools/disk.py extracts them", open(tmp + "/out/home/big", "rb").read() == bytes(range(256)) * 8000)

    with Boot() as vm:
        out = vm.run("cat /home/b.txt") + vm.run("ls /home")
        with open(image, "rb") as f:
            check("disk: one with another name in its label gets the new one", f.read(512) == label and label.startswith(b"planpi disk 3\n"), label[:30])
        check("disk: files are there after a restart", "first" in out and "a.txt" not in out and re.search(r" 0  empty", out), out)
        vm.put("/look.py", "import os\nprint(open('/home/big', 'rb').read() == bytes(range(256)) * 8000, open('/home/deep/er/é ü.txt').read() == 'ünï')")
        out = vm.run("python /look.py")
        check("disk: their contents too", "True True" in out, out)
        out = vm.run("hello") + vm.run("ls /bin")
        check("disk: changed and deleted programs stay so", "my own hello" in out and "guess" not in out, out)
        out = vm.run("ls /windows") + vm.run("cat /windows/note/contents")
        check("disk: windows stay, except those of programs", "Still here" in out and "Calculator" not in out, out)
        vm.run("write /home/late.txt later")
        time.sleep(2.5)
    with Boot() as vm:                          # the machine was switched off without a word
        check("disk: saved without being asked", "later" in vm.run("cat /home/late.txt"))
        vm.run("rm /home/deep")
        vm.send("reboot")
        vm.wait("Type 'help'")
        vm.prompt()
        out = vm.run("ls /home") + vm.run("cat /look.py")
        check("disk: reboot saves; deleted folders stay deleted", "folder  deep" not in out and "import os" in out, out)
        vm.put("/many.py", """
import planpi, os
os.mkdir('/m')
for i in range(3000):
    with open('/m/%d' % i, 'w') as f: f.write('x' * i)
print(planpi.sync())
for i in range(3000):
    if i % 3: os.remove('/m/%d' % i)
for i in range(30):
    with open('/m/again', 'w') as f: f.write(str(i) * 600000)
    planpi.sync()
print('done', sum(len(open('/m/%d' % i).read()) for i in range(0, 3000, 3)))
""")
        t = time.time()
        out = vm.run("python /many.py")
        check("disk: many files, and more written than fits at once", "True" in out and "done 1498500" in out, out)
        off(vm)
    with Boot() as vm:
        vm.put("/count.py", "import os\nprint(len(os.listdir('/m')), sum(len(open('/m/' + n).read()) for n in os.listdir('/m')), open('/m/again').read()[-4:])")
        out = vm.run("python /count.py")
        check("disk: they are all there", "1001 2698500 2929" in out, out)
        off(vm)

    # Too little memory for the files: nothing on the disk may change.
    before = open(image, "rb").read()
    with Boot("12M") as vm:
        out = vm.boot
        check("disk: left alone without enough memory", "NOT saved" in out, out)
        vm.run("write /x.txt x")
        check("disk: sync says that it can't", "not saved" in vm.run("sync"))
        time.sleep(1.5)
    check("disk: unchanged", open(image, "rb").read() == before)

    # A newer kernel's programs replace only those that weren't changed.
    other = os.path.join(tmp, "root")
    subprocess.run(["cp", "-rL", "root", other], check=True)        # L: a copy also where root is a link; the next lines change it
    open(other + "/bin/hello.py", "w").write("print('hello 2')\n")
    open(other + "/bin/primes.py", "w").write("print('primes 2')\n")
    open(other + "/bin/new.py", "w").write("print('new')\n")
    os.remove(other + "/bin/spin.py")
    subprocess.run(["make", "-s", f"ROOT={other}", f"BUNDLE={tmp}/bundle.o", f"KERNEL={tmp}/planpi.elf"], check=True, capture_output=True)
    old, kernel = kernel, tmp + "/planpi.elf"
    with Boot() as vm:
        out = vm.boot + vm.run("hello") + vm.run("primes") + vm.run("new") + vm.run("ls /bin")
        check("disk: a new kernel updates programs, but not changed ones", "hello.py has a new version; yours was kept" in out and "my own hello" in out
              and "primes 2" in out and "\nnew\r" in out and "spin" not in out and "guess" not in out, out)
        off(vm)
    kernel = old

    # Disks that aren't ours
    data = b"some other file system" * 1000
    new(16 << 20, data)
    with Boot() as vm:
        check("disk: other data is left alone", "something else" in vm.boot and "NOT saved" in vm.boot, vm.boot)
        vm.run("write /x.txt x")
        vm.run("sync")
        time.sleep(1.5)
    check("disk: other data is still there", open(image, "rb").read(len(data)) == data)
    new(1 << 20)
    with Boot() as vm:
        check("disk: too small", "smaller than" in vm.boot, vm.boot)
        check("disk: works without", "Hello, world" in vm.run("hello"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "build/planpi.elf")
