"""Files that survive a restart: in QEMU, with a disk image."""
import os, re, subprocess, sys, tempfile, time

from smoke import VM, check

TOOL = os.path.join(os.path.dirname(__file__), "..", "tools", "disk.py")


def main(kernel):
    with tempfile.TemporaryDirectory() as tmp:
        use(kernel, tmp)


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
            check("disk: one with another name in its label gets the new one", f.read(512) == label and label.startswith(b"planpi disk 1\n"), label[:30])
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
    with Boot("10M") as vm:
        out = vm.boot
        check("disk: left alone without enough memory", "NOT saved" in out, out)
        vm.run("write /x.txt x")
        check("disk: sync says that it can't", "not saved" in vm.run("sync"))
        time.sleep(1.5)
    check("disk: unchanged", open(image, "rb").read() == before)

    # A newer kernel's programs replace only those that weren't changed.
    other = os.path.join(tmp, "root")
    subprocess.run(["cp", "-r", "root", other], check=True)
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
