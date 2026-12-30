"""scp and sftp: with a real OpenSSH server on this computer, that has a key and a home of its own, and with one that lies."""
import os, re, signal, subprocess, sys, tempfile, time

from far import LIAR, SFTP
from smoke import VM, check
from ssh import ME, SSHD, Real, answer


def scp(kernel):
    if not SSHD or not SFTP:
        print("      there is no sshd with sftp here: scp isn't tested")
        return
    with tempfile.TemporaryDirectory() as folder:
        home = folder + "/home"
        os.mkdir(home)
        with open(folder + "/run", "w") as f:
            f.write(f"#!/bin/bash\nexport HOME={home}\ncd $HOME\nexec /bin/bash --norc --noprofile -c \"$SSH_ORIGINAL_COMMAND\"\n")
        os.chmod(folder + "/run", 0o755)
        with open(folder + "/liar.py", "w") as f:
            f.write(LIAR.replace("FOLDER", folder).replace("/top/", "/").replace("/top", "/"))
        with open(folder + "/mode", "w") as f:
            f.write("usual")
        os.chmod(folder + "/liar.py", 0o755)
        servers = [Real(folder, "ed25519", f"Subsystem sftp {s}") for s in (SFTP, folder + "/liar.py")]
        vm = VM(kernel, "128M", usual=True, extra=["-nic", "user,model=e1000"])
        try:
            time.sleep(3)
            vm.send("ssh-keygen")
            out = answer(vm, "none: ", "") + vm.prompt()
            with open(folder + "/authorized", "w") as f:
                f.write(re.search(r"ssh-ed25519 \S+ planpi", out)[0] + "\n")
            commands(vm, servers[0].port, home)
            session(vm, servers[0].port, home)
            safe(vm, servers[0].port, home)
            liar(vm, servers[1].port, folder)
        finally:
            vm.close()
            for s in servers:
                s.close()


def commands(vm, port, home):
    P, T = f"-P {port}", f"{ME}@10.0.2.2"

    def there(name, mode="r"):
        with open(f"{home}/{name}", mode) as f:
            return f.read()

    def gone():
        for _ in range(20):
            out = vm.run("ls /far")
            if "scp-" not in out and "sftp-" not in out:
                return True
            time.sleep(0.3)
        return out
    os.makedirs(home + "/tree/a/b")
    os.mkdir(home + "/texts")
    big = os.urandom(400001) * 3
    for n, data in {"one.txt": b"one\n", "two.txt": b"two\n", "with space.txt": "κενό\n".encode(), "tree/x": b"x\n", "tree/a/b/y": b"y\n", "big": big, "closed": b"c"}.items():
        with open(f"{home}/{n}", "wb") as f:
            f.write(data)
    os.chmod(home + "/closed", 0)
    for n, to in {"tree/loop": ".", "tree/up": "/", "tree/dead": "nothing", "linked": "tree", "tree/file": "../one.txt"}.items():
        os.symlink(to, f"{home}/{n}")
    vm.put("/home/n.txt", "from Plan Pi\n")
    out = vm.run("scp") + vm.run("scp a") + vm.run("scp -P 0 a b") + vm.run("scp a server:") + vm.run("scp -x a b") + vm.run("sftp") + vm.run("sftp server") + vm.run("sftp a@b c")
    check("scp: mistakes in the line", out.count("copies files from or to") >= 5 and "from 1 to 65535" in out and out.count("who are you there") == 1 and out.count("where to?") == 2 and "Traceback" not in out, out)
    vm.send(f"scp {P} /home/n.txt {T}:")
    out = answer(vm, "(yes/no) ", "yes") + vm.prompt()
    check("scp: a file to there", there("n.txt") == "from Plan Pi\n" and "n.txt" in out and "100%" in out, out)
    check("scp: the connection ends with it", gone() is True)
    out = vm.run(f"scp {P} {T}:one.txt /home/got.txt") + vm.run("cat /home/got.txt") + vm.run(f"scp {P} {T}:'with space.txt' /home/texts") + vm.run(f"scp -q {P} {T}:{home}/two.txt /home") + vm.run("cat /home/two.txt") + vm.run("ls /home")
    check("scp: from there, relative and absolute", out.count("one\r\n") == 1 and out.count("two\r\n") == 1 and "texts" in out and "got.txt" in out, out)
    vm.run("mkdir /home/in")
    out = vm.run(f"scp -q {P} {T}:'*.txt' {T}:nothing {T}:closed {T}:tree /home/in") + vm.run("ls /home/in")
    listed = out.split("ls /home/in")[1]
    check("scp: several, with *", all(n in listed for n in ("one.txt", "two.txt", "with space.txt", "n.txt")), out)
    check("scp: says what didn't work", "nothing: no such file" in out and "closed: not allowed" in out and "tree: is a folder; -r" in out and "tree" not in listed, out)
    out = vm.run("echo $?") if False else vm.run(f"python -c \"import planpi; print('status', planpi.run('/bin/scp.py', '-q', '-P', '{port}', '{T}:nothing', '/home/in'), planpi.run('/bin/scp.py', '-q', '-P', '{port}', '{T}:one.txt', '/home/in'))\"")
    check("scp: its status", "status 1 0" in out, out)
    t = time.time()
    out = vm.run(f"scp {P} {T}:big /home/big") + vm.run(f"scp {P} /home/big {T}:big2")
    check(f"scp: 1.2 MB, there and back ({time.time() - t:.1f} s)", there("big2", "rb") == big, out)
    out = vm.run(f"scp -r {P} {T}:tree /home/tree") + vm.run("find /home/tree")
    found = out.split("find /home/tree")[1]
    check("scp -r: a folder", all(f"/home/tree/{n}" in found for n in ("x", "a/b/y", "file")) and "loop" not in found and "/up" not in found, out)
    check("scp -r: says what is left out", "loop: not copied, it is a link" in out and "up: not copied" in out and "tree: 1 not copied" in out, out)
    out = vm.run(f"scp -qr {P} /home/tree {T}:texts") + vm.run(f"scp -qr {P} /home/tree {T}:new") + vm.run(f"scp -qr {P} {T}:linked /home/linked") + vm.run("cat /home/linked/a/b/y")
    check("scp -r: to there; into a folder, or as a new one", there("texts/tree/a/b/y") == "y\n" and there("new/a/b/y") == "y\n" and "\ny\r" in out, out)
    out = vm.run(f"scp -q {P} {T}:one.txt {T}:texts/copy") + vm.run(f"scp -q {P} {T}:one.txt {T}:one.txt") + vm.run(f"scp -qr {P} {T}:tree {T}:tree/a")
    check("scp: there to there, but not onto itself", there("texts/copy") == "one\n" and there("one.txt") == "one\n" and "same file" in out and "into itself" in out and not os.path.exists(home + "/tree/a/tree"), out)
    out = vm.run(f"scp -q {P} /home/n.txt {T}:nofolder/") + vm.run(f"scp -q {P} /home/n.txt {T}:no/where") + vm.run(f"scp -q {P} /home/n.txt /home/two.txt {T}:one.txt")
    check("scp: where it can't go", not os.path.exists(home + "/nofolder") and "nofolder: is not a folder" in out and "no/where: no such" in out and "one.txt: is not a folder" in out and there("one.txt") == "one\n", out)
    out = vm.run(f"scp -P 1 /home/n.txt {T}:") + vm.run(f"scp -i none {P} /home/n.txt {T}:")
    check("scp: no connection", out.count("scp: ") == 2 and "Traceback" not in out, out)
    check("scp: nothing stays open", gone() is True)
    return gone


def session(vm, port, home):
    line = f"sftp -P {port} {ME}@10.0.2.2"

    def say(text):
        vm.send(text)
        return vm.wait("sftp> ", 60)
    os.mkdir(home + "/Ελλάδα")
    vm.send(line)
    vm.wait("sftp> ", 60)
    out = say("pwd") + say("ls") + say("ls -l one.txt tree") + say("cd tree/a") + say("pwd") + say("ls") + say("cd ..") + say("cd nowhere") + say("cd x") + say("pwd")
    check("sftp: looks around", f"{home}\r" in out and "tree/\r" in out and re.search(r"4 B  20\d\d-\d\d-\d\d \d\d:\d\d  one.txt", out) and f"{home}/tree/a\r" in out and "\nb/\r" in out
          and "nowhere: no such file" in out and "x: is not a folder" in out and out.rstrip().endswith(f"{home}/tree\r\nsftp>"), out)
    out = say("ls -l") + say("ls /") + say("cd")
    check("sftp: links, and all of the server", "loop/ (link)" in out and "etc/" in out, out)
    out = say("lcd /home/in") + say("lpwd") + say("get one.txt 1") + say("get tree") + say("get -r tree t") + say("mget '*.txt'") + say("lls") + say("lmkdir here") + say("lls -l")
    check("sftp: gets files", "/home/in\r" in out and "tree: is a folder; -r" in out and "\n1\r" in out and "\nt/\r" in out and "here/" in out, out)
    out = say("mkdir Ελλάδα/m") + say("put 1 Ελλάδα/ένα") + say("mput 1 two.txt nix") + say("put -r t") + say("cd Ελλάδα") + say("put 1") + say("rename 1 2") + say("rename 2 m") + say("rename ένα m/2")
    check("sftp: puts files, and renames", os.path.isdir(home + "/Ελλάδα/m") and sorted(os.listdir(home + "/Ελλάδα")) == ["m", "ένα"] and os.path.exists(home + "/t/a/b/y") and os.path.exists(home + "/Ελλάδα/m/2") and "exists already" in out and "nix: no such" in out, out)
    os.symlink("../tree", home + "/Ελλάδα/way")
    out = say("rm ένα") + say("rm m") + say("rmdir m") + say("rm m/2") + say("rmdir m") + say("rm way") + say("rm none*") + say("rm")
    check("sftp: deletes, and only the link", os.listdir(home + "/Ελλάδα") == [] and os.path.exists(home + "/tree/x") and "m: is a folder" in out and "not empty" in out and "nothing fits" in out and "use it like this: rm" in out, out)
    out = say("nonsense") + say("get 'open") + say("get -z a") + say("help") + say("")
    check("sftp: mistakes, and help", "no command nonsense" in out and "Traceback" not in out and "unknown option -z" in out and "mget [-r]" in out, out)
    # nobody else gets in
    vm.keys("ctrl-d")
    vm.prompt()

    vm.put("/home/batch", "# one\ncd texts\n-rm nothing\nput /home/n.txt b1\nrm nothing\nput /home/n.txt b2\n")
    out = vm.run(line.replace("sftp ", "sftp -b /home/batch "))
    check("sftp -b: ends at the first mistake", os.path.exists(home + "/texts/b1") and not os.path.exists(home + "/texts/b2") and "sftp> cd texts" in out, out)
    out = vm.run(f"echo put /home/n.txt piped | {line}")
    check("sftp: commands from a pipe", os.path.exists(home + "/piped"), out)
    vm.run("cd /home/in")
    out = vm.run(line + ":tree/x") + vm.run("cat x") + vm.run("cd /")
    check("sftp: with a file, gets it", "\nx\r" in out, out)


def safe(vm, port, home):
    P, T = f"-P {port}", f"{ME}@10.0.2.2"
    vm.put("/home/spy.py", """import os, sys, planpi
for n in os.listdir('/far'):
    if n[:4] in ('scp-', 'sftp'):
        print('sees', n)
        top = '/far/' + n
        for what, f in (('list', lambda: os.listdir(top)), ('list2', lambda: os.listdir(top + HOME)), ('stat', lambda: os.stat(top + HOME + '/one.txt')), ('read', lambda: open(top + HOME + '/one.txt').read()),
                        ('write', lambda: open(top + HOME + '/spied', 'w')), ('remove', lambda: os.remove(top + HOME + '/one.txt')), ('about', lambda: planpi.far_about(top + HOME)), ('mkdir', lambda: os.mkdir(top + HOME + '/spied'))):
            try: print(what, 'DID', f())
            except OSError as e: print(what, e.errno)
""".replace("HOME", repr(home)))
    vm.put("/home/slow.py", f"""import os, planpi, sys, time
pid = planpi.spawn('/bin/sftp.py', '-b', '/home/wait', '-P', '{port}', '{T}')
for i in range(100):
    if any(n.startswith('sftp-') for n in os.listdir('/far')): break
    time.sleep(0.1)
time.sleep(1)
planpi.run('/bin/python.py', '/home/spy.py') if os.path.exists('/bin/python.py') else planpi.run('/home/spy.py')
planpi.kill(pid)
time.sleep(4)
print('left', [n for n in os.listdir('/far') if n.startswith('sftp-')])
""")
    vm.put("/home/wait", "\n".join(["ls -l"] * 3000) + "\n")
    out = vm.run("python /home/slow.py > /home/slow.txt") + vm.run("grep -E '^(sees|list|list2|stat|read|write|remove|about|mkdir|left) ' /home/slow.txt") + vm.run("tail -3 /home/slow.txt")
    got = re.findall(r"^(list|list2|stat|read|write|remove|about|mkdir) (.*)\r$", out, re.M)
    check("sftp: no other program can use its folder", "sees sftp-" in out and len(set(got)) == 8 and all(r == "13" for _, r in got) and not os.path.exists(home + "/spied"), out)
    check("sftp: when it is killed, the connection ends", "left []" in out, out)

    out = vm.run(f"scp -q {P} /home/ssh/keys/id_ed25519 {T}:stolen") + vm.run("scp /home/ssh/keys/id_ed25519 /home/stolen") + vm.run(f"scp -qr {P} /home/ssh {T}:stolen2")
    check("scp: nobody gets the keys with it", not os.path.exists(home + "/stolen") and "not allowed" in out and not any("id_ed25519" in f for _, _, f in os.walk(home + "/stolen2")) and "stolen" not in vm.run("ls /home"), out)
    vm.put("/home/hidden.txt", "hidden\n")
    vm.admin("cp /limits/everyone /home/everyone")
    vm.admin("echo 'hide: /home/hidden.txt' >> /limits/everyone")
    out = vm.run(f"scp -q {P} /home/hidden.txt {T}:") + vm.run(f"scp -q {P} {T}:one.txt /lib/one.txt")
    check("scp: has only the rights of its user", not os.path.exists(home + "/hidden.txt") and out.count("not allowed") == 2, out)
    vm.admin("cp /home/everyone /limits/everyone")
    out = vm.admin(f"scp -q {P} {T}:one.txt /lib/one.txt") + vm.run("cat /lib/one.txt")
    check("scp: with sudo, those of the administrator", "\none\r" in out, out)
    vm.admin("rm /lib/one.txt")
    check("scp: far doesn't show it", "No folder" in vm.run("far"))


def liar(vm, port, folder):
    vm.run("mkdir /home/lies")
    vm.send(f"scp -r -P {port} {ME}@10.0.2.2:/ /home/lies")
    out = answer(vm, "(yes/no) ", "yes") + vm.prompt()
    names = vm.run("find /home/lies")
    check("scp: a server's odd names do no harm", "Traceback" not in out and "/home/lies/good" in names and "evil" not in vm.run("ls /home") + names and "root:" not in vm.run("cat /home/lies/passwd") and "not copied" in out, (out, names))
    with open(folder + "/mode", "w") as f:
        f.write("more")
    out = vm.run(f"scp -P {port} {ME}@10.0.2.2:/good /home/lies/more")
    check("scp: nor do wrong answers", "Traceback" not in out and ("connection" in out or "scp: " in out) and "still" in vm.run("echo still"), out)


if __name__ == "__main__":
    scp(sys.argv[1])
