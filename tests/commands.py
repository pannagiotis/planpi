"""The commands, pipes and redirection, used through the shell."""
import os, re, sys, time

from smoke import VM, check


def commands(vm):
    def shows(line, *expected):
        """Checks the exact lines that a command prints."""
        out = vm.run(line).replace("\r", "").split("\n", 1)[1]
        out = out[:out.rindex("planpi:")]
        want = "".join(e + "\n" for e in expected)
        check(f"command: {line}", out == want, (out, want))

    def has(line, pattern):
        out = vm.run(line)
        check(f"command: {line}", re.search(pattern, out, re.S), out)

    vm.run("mkdir /t")
    vm.run("cd /t")
    vm.put("/t/a.txt", "pear 3\napple 10\nPear 2\nfig 1\napple 10\nfig")
    # Files
    shows("mkdir d d/e")
    shows("touch d/e/empty 'two words.txt'")
    shows("cp a.txt b.txt")
    shows("cp -v a.txt b.txt d", "a.txt -> d/a.txt", "b.txt -> d/b.txt")
    shows("cp d copy")
    shows("find copy", "copy", "copy/a.txt", "copy/b.txt", "copy/e", "copy/e/empty")
    shows("find copy -type f -name '*.txt'", "copy/a.txt", "copy/b.txt")
    has("cp d d/e", "into itself")
    has("cp a.txt a.txt", "onto or into itself")
    has("cp nothing x", "nothing: no such file")
    has("cp a.txt b.txt nofolder", "nofolder is not a folder")
    shows("mv copy moved")
    shows("mv b.txt 'c d.txt'")
    shows("mv 'c d.txt' moved")
    has("mv moved moved/e", "into itself")
    has("rmdir moved", "moved: the folder is not empty")
    shows("rm moved/e/empty")
    shows("rmdir moved/e")
    shows("ls moved", *(f"{41:6}  {n}" for n in ("a.txt", "b.txt", "c d.txt")))
    shows("rm moved/*")
    shows("rmdir moved")
    has("rmdir moved", "no such file or folder")
    shows("pwd", "/t")

    # Text
    shows("head -2 a.txt", "pear 3", "apple 10")
    shows("tail -n 2 a.txt", "apple 10", "fig")
    shows("grep -i pear a.txt", "pear 3", "Pear 2")
    shows("grep -n '^f' a.txt", "4:fig 1", "6:fig")
    shows("grep -vc a a.txt", "2")
    shows("grep -rl apple .", "./a.txt", "./d/a.txt", "./d/b.txt")
    shows("sort -u a.txt", "Pear 2", "apple 10", "fig", "fig 1", "pear 3")
    shows("sort -rnk 2 a.txt", "apple 10", "apple 10", "pear 3", "Pear 2", "fig 1", "fig")
    shows("wc a.txt", "      5      11      41 a.txt")
    shows("cut -f 1 a.txt | sort | uniq -c", "      1 Pear", "      2 apple", "      2 fig", "      1 pear")
    shows("cut -c 1-2 a.txt | head -1", "pe")
    shows("seq 3 5 | tr 3-5 a-c", "a", "b", "c")
    vm.run("sort a.txt > s.txt")
    shows("diff a.txt a.txt")
    vm.run("write x.txt one"); vm.run("echo two >> x.txt"); vm.run("cp x.txt y.txt"); vm.run("echo three >> y.txt")
    shows("diff x.txt y.txt", "line 3:", "+ three")
    has("cp --help", "copies a file or folder")
    has("sort -z", "unknown option -z")
    has("df", r"used of 1[345]\.\d MB")
    has("du d", r"B  d/")
    has("date %Y", r"\n20\d\d\r")

    for name in sorted(os.listdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../root/bin"))):
        has(name[:-3] + " --help", r"\n" + name[:-3] + r"\b")

    # Pipes and files
    shows("echo 'a | b > c' \"it's\"", "a | b > c it's")
    shows("cat a.txt | grep apple | wc -l", "      2 ")
    shows("ls /t | grep txt | wc -l", "      5 ")
    shows("cat < a.txt | head -1", "pear 3")
    shows("grep fig < a.txt > out.txt")
    shows("cat out.txt", "fig 1", "fig")
    shows("echo more>>out.txt")
    shows("cat -n out.txt", "     1  fig 1", "     2  fig", "     3  more")
    shows("echo x | tee t1 t2 | cat", "x")
    shows("cat t1 t2", "x", "x")
    shows("seq 100000 | head -2", "1", "2")                         # head ends first
    shows("seq 30000 | sort -n | tail -1", "30000")                 # more than a pipe holds
    shows("echo a*.txt *z d/?.txt '*'", "a.txt *z d/a.txt d/b.txt *")
    shows("echo two* | cat", "two words.txt")
    shows("cat two* a.txt | wc -l", "      5 ")
    has("cat a.txt | nothing", "unknown command 'nothing'")
    has("nothing | cat", "unknown command 'nothing'")
    has("cat a.txt |", "a program is missing")
    has("sort < nofile", "cannot read /t/nofile")
    has("echo x > /no/file", "cannot write /no/file")
    has("python -c \"import sys; print('to the console', file=sys.stderr); print('piped')\" | tr p P", "to the console.*PiPed")
    has("python -c \"1/0\" | cat", "ZeroDivisionError")
    vm.put("up.py", "for i in range(2):\n    print(input('? ').upper())\nimport sys\nprint(sys.stdin.read(), sys.stdin.isatty())")
    shows("cat a.txt | up.py", "? PEAR 3", "? APPLE 10", "Pear 2", "fig 1", "apple 10", "fig False")
    vm.send("spin | cat")
    time.sleep(0.6)
    vm.keys("ctrl-c")
    vm.prompt()
    out = vm.run("ps")
    check("command: Ctrl-C stops a pipeline", "spin" not in out and "cat" not in out, out)
    vm.send("spin | spin | cat")
    time.sleep(0.6)
    vm.keys("ctrl-backslash")
    vm.prompt()
    out = vm.run("ps")
    check("command: Ctrl-\\ too", "spin" not in out and "cat" not in out, out)
    vm.send("cat | tr a-z A-Z")
    time.sleep(0.5)
    vm.type("hello\r")
    vm.wait("HELLO")
    vm.type("\x04")
    vm.prompt()
    vm.send("seq 100 | less")
    vm.wait("23 of 100")
    vm.type(" ")
    vm.wait("46 of 100")
    vm.type("/77\r")
    vm.wait("99 of 100")
    vm.type("q")
    vm.prompt()
    vm.run("seq 3 | cat > bg.txt &")
    time.sleep(0.5)
    shows("cat bg.txt", "1", "2", "3")

    used = lambda: int(re.search(r"heap: +(\d+)", vm.run("mem"))[1])
    vm.run("seq 10 | head -1")
    time.sleep(0.3)
    before = used()
    for line in ("seq 5000 | head -1", "ls /lib | sort | uniq", "cat a.txt | nothing", "nothing < a.txt | cat", "echo x > /no/f | cat"):
        vm.run(line)
    time.sleep(0.3)
    check("command: pipes leave no memory behind", used() == before, (before, used()))
    vm.run("cd /")
    vm.run("rm /t")


if __name__ == "__main__":
    vm = VM(sys.argv[1] if len(sys.argv) > 1 else "build/planpi.elf")
    try:
        commands(vm)
    finally:
        vm.close()
