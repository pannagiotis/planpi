"""Programs in user mode: machine code that tries to break out, and Python there."""
import hashlib, os, re, struct, subprocess, sys, tempfile, time

from smoke import VM, check

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STOPPED = """read kernel|read heap|read low|read null|read card|read below stack|read after heap|write kernel|write code|write heap|jump kernel|cli
|cli after popf|hlt|in|out|yield|irq|int 8|int 14|int 128|cr0|cr3|msr|lgdt|lidt|invlpg|clts|kernel segment|tss segment|far call|far call tss|iret to kernel
|nested task|sysenter|syscall|ud2|divide|trap flag|trap flag call|no stack|kernel stack|deep|print kernel|print across|print around|print gap
|read to kernel|read to code|random to kernel|write from kernel|path in kernel|replace from kernel|stats to kernel|about to kernel|line to kernel
|send from kernel|receive to kernel|task to kernel|screen|no such call|no such call 2""".replace("\n", "").split("|")


FREE = """path from kernel|arguments from kernel|shell from kernel|shell to kernel|shell to kernel 2|feed from kernel|name to kernel|after the screen|smaller screen|closed screen
|event to kernel|console from kernel|place to kernel|text to kernel|paste from kernel""".replace("\n", "").split("|")


def with_attack(folder):
    """The kernel with tests/user/attack.c beside Python in its program for user mode."""
    flags = "-m32 -march=i686 -std=gnu11 -O1 -ffreestanding -fno-pie -fno-stack-protector -fno-asynchronous-unwind-tables -mgeneral-regs-only -w".split()
    link = ["ld", "-m", "elf_i386", "-nostdlib", "-z", "noexecstack"]
    run = lambda *command: subprocess.run(command, check=True, cwd=ROOT, capture_output=True, text=True).stdout
    parts, objects = run("make", "-s", "user-objects").split(), run("make", "-s", "objects").split()
    user = folder + "/user"
    run("gcc", *flags, "-c", "tests/user/attack.c", "-o", user + ".o")
    run(*link, "-T", "src/user/linker.ld", "-o", user + ".elf", user + ".o", *parts)
    run("objcopy", "-O", "binary", user + ".elf", user + ".bin")
    symbols = {name: int(at, 16) for at, _, name in (line.split() for line in run("nm", user + ".elf").splitlines() if len(line.split()) == 3)}
    with open(user + ".bin", "r+b") as f:       # struct user_header: magic, start, interrupt
        f.seek(4)
        f.write(struct.pack("<II", symbols["attack_start"], symbols["attack_interrupt"]))
    run("gcc", *flags, f'-DUSER_BIN="{user}.bin"', "-c", "src/boot.S", "-o", folder + "/boot.o")
    run(*link, "-T", "linker.ld", "-o", folder + "/kernel.elf", folder + "/boot.o", *(o for o in objects if not o.endswith("/boot.S.o")))
    return folder + "/kernel.elf"


def prepare(vm):
    for line in ("mkdir /evil", "mkdir /secret", "mkdir /drop", "mkdir /empty", "mkdir /windows", "write /evil/file abcdef", "write /secret/file secret", "write /drop/there old"):
        vm.run(line)
    vm.put("/apps/evil.py", "print(1)\n")
    vm.put("/apps/free.py", "print(1)\n")
    vm.put("/limits/apps/evil.py", "read: /lib /evil\nwrite: /evil\nadd: /drop\nown: /windows\nnetwork: internet\n")


PYTHON = """import hashlib, hmac, planpi, os, sys, socket, ssl
print(hashlib.sha512(b'planpi').hexdigest() == %r, hashlib.sha384(b'x' * 999).hexdigest() == %r)
print(2.0 ** 0.5, 10 ** 40 // 7, sorted(os.listdir('/evil')), [t[1] for t in planpi.tasks()])
def deep(n): return deep(n + 1)
try: deep(0)
except RecursionError: print('too deep')
try: x = [bytes(1 << 20) for i in range(100)]
except MemoryError: print('too much')
x = None
print(sum(len(bytes(200000)) for i in range(300)), sys.stdin.read())
"""


def python(kernel):
    vm = VM(kernel)
    try:
        prepare(vm)
        data = [hashlib.sha512(b"planpi").hexdigest(), hashlib.sha384(b"x" * 999).hexdigest()]
        vm.put("/apps/evil.py", PYTHON % tuple(data))
        out = vm.run("echo through a pipe | /apps/evil.py | cat").replace("\r", "")
        check("user mode: Python", "\nTrue True\n1.4142135623730951 1428571428571428571428571428571428571428 ['file'] ['evil.py']\ntoo deep\ntoo much\n60000000 through a pipe\n" in out, out)
        vm.put("/apps/evil.py", "while True: pass\n")
        vm.run("/apps/evil.py &")
        out = vm.run("ps")
        check("user mode: ps shows it", re.search(r" user +evil.py", out) and re.search(r" kernel +shell", out), out)
        vm.run("kill " + re.search(r"(\d+) .*evil", out)[1])
        time.sleep(0.2)
        check("user mode: kill", "evil" not in vm.run("ps"))
    finally:
        vm.close()


def attack(kernel, seeds=5):
    python(kernel)
    with tempfile.TemporaryDirectory() as folder:
        kernel = with_attack(folder)
        for cpu in ("qemu32,+rdrand,+smep,+smap,+umip,+ssse3,+sse4.1,+aes,+pclmulqdq", "qemu32,+rdrand"):      # with and without the CPU's extra protection
            kind = "" if "smap" in cpu else " (old CPU)"
            vm = VM(kernel, extra=["-cpu", cpu, "-nic", "user,model=e1000"])
            try:
                prepare(vm)
                memory = lambda: [int(n) for n in re.search(r"pages: (\d+) free(?:.|\n)*heap: +(\d+) bytes", vm.run("mem")).groups()]
                vm.run("/apps/free.py smaller screen")     # the heap keeps the pages it once had, for the next time
                vm.run("/apps/evil.py ud2")
                time.sleep(1)                   # until that one is gone completely
                before = memory()
                wrong = []
                for name in STOPPED:
                    out = vm.run("/apps/evil.py " + name)
                    if "/apps/evil.py was stopped" not in out or "survived" in out:
                        wrong.append((name, out))
                check(f"user mode{kind}: {len(STOPPED)} attempts to break out only stop the program", not wrong, wrong)
                wrong = []
                for name in STOPPED + FREE:
                    out = vm.run("/apps/free.py " + name)
                    if "/apps/free.py was stopped" not in out or "survived" in out:
                        wrong.append((name, out))
                check(f"user mode{kind}: {len(STOPPED + FREE)} attempts of a program without limits, too", not wrong, wrong)
                for name in ("bad stack call", "odd flags", "odd segments", "float"):      # float: QEMU has no such exceptions
                    out = vm.run("/apps/evil.py " + name)
                    check(f"user mode{kind}: {name}", "survived" in out or name == "float" and "was stopped" in out, out)
                time.sleep(0.3)
                after = memory()               # the shell's history grows, too
                check(f"user mode{kind}: gives all memory back", after[0] == before[0] and after[1] - before[1] < 3000, (after, before))

                vm.run("mkdir /net/hand")
                vm.run("write /net/hand/contents to: 10.0.2.2 9")
                vm.send("/apps/evil.py rules &")
                vm.wait("no:\r\n")
                no, yes = vm.wait("yes:\r\n"), vm.wait("now\r\n")
                vm.send("write /drop/new others")
                vm.wait("no longer:\r\n")
                later = vm.wait("CALL_WRITE=") + vm.wait("\n")
                vm.send("echo syn''" "c")
                vm.wait("\nsync")
                vm.prompt()
                check(f"user mode{kind}: the kernel itself refuses what limits forbid",
                      no.count("=") == 48 and all(int(n) <= 0 for n in re.findall(r"=(-?\d+)", no)) and "others=0" in no, no)
                check(f"user mode{kind}: and allows the rest", re.findall(r"=(-?\d+)", yes) == ["7", "1", "1", "1", "1", "1", "1"], yes)
                check(f"user mode{kind}: a file it made is its own only until somebody else writes it", re.findall(r"=(-?\d+)", later) == ["0", "0"], later)
                out = vm.run("cat /secret/file") + vm.run("cat /drop/there") + vm.run("ls /secret /limits/apps") + vm.run("cat /limits/apps/evil.py")
                check(f"user mode{kind}: nothing was changed", "secret" in out and "old" in out and "read: /lib" in out and "\nnew" not in out, out)

                vm.send("/apps/evil.py interrupt")
                vm.wait("ready")
                vm.type("\x03")
                out = vm.prompt()
                check(f"user mode{kind}: Ctrl-C", "interrupts=1" in out and "survived" in out, out)
                vm.send("/apps/evil.py bad stack interrupt")
                vm.wait("ready")
                time.sleep(0.3)
                vm.type("\x03")
                out = vm.prompt()
                check(f"user mode{kind}: Ctrl-C without a stack", "survived" not in out, out)
                out = vm.run("/apps/evil.py all memory")
                check(f"user mode{kind}: can't take all memory", "survived" in out and "still" in vm.run("echo still here") and "Hello" in vm.run("hello"), out)

                finished = 0
                for i in range(seeds):
                    vm.send("/apps/evil.py fuzz")
                    out = vm.wait("planpi:", 120) + vm.wait("> ")
                    finished += "done" in out
                    if "PANIC" in out:
                        break
                out += vm.run("memtest") + vm.run("cat /secret/file") + vm.run("cat /drop/there")
                check(f"user mode{kind}: random system calls ({seeds} times)", finished == seeds and "memtest: ok" in out and "secret" in out and "old" in out, (finished, out))
                finished = 0
                for i in range(seeds):
                    vm.send("/apps/free.py fuzz free")
                    out = vm.wait("planpi:", 120) + vm.wait("> ")
                    finished += "done" in out
                    if "PANIC" in out:
                        break
                out += vm.run("memtest") + vm.run("ps")
                check(f"user mode{kind}: random calls that only programs without limits may use ({seeds} times)", finished == seeds and "memtest: ok" in out, (finished, out[-3000:]))
            finally:
                vm.close()


if __name__ == "__main__":
    attack(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 5)
