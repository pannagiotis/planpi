"""far: folders of a real OpenSSH server on this computer, with a key and a home of its own, and of one that lies."""
import hashlib, os, re, signal, subprocess, sys, tempfile, time

from smoke import VM, check
from ssh import ME, SSHD, Real, answer

SFTP = next((p for p in ("/usr/lib/openssh/sftp-server", "/usr/libexec/openssh/sftp-server", "/usr/lib/ssh/sftp-server") if os.path.exists(p)), None)

# Speaks SFTP, and says what the file "mode" says. Runs on this computer, in a temporary folder.
LIAR = r'''#!/usr/bin/env python3
import os, struct, sys, time
mode = open("FOLDER/mode").read().strip()
n4 = lambda n: struct.pack(">I", n & 0xffffffff)
s = lambda b: n4(len(b)) + b
def send(b): os.write(1, n4(len(b)) + b)
def get(n):
    d = b""
    while len(d) < n:
        p = os.read(0, n - len(d))
        if not p: sys.exit()
        d += p
    return d
def attrs(m, size=5): return n4(5) + struct.pack(">Q", size) + n4(m)
DIR, REG, LNK = 0o40755, 0o100644, 0o120777
names = [(b"good", REG, 5), (b"../evil", REG, 5), (b"/etc/passwd", REG, 5), (b"a\nb", REG, 5), (b"\xff\xfe", REG, 5), (b"", REG, 5), (b"x" * 256, REG, 5), (b"nul\0x", REG, 5),
         (b"good", REG, 9), (b".", DIR, 0), (b"..", DIR, 0), (b"\x1b[31mred", REG, 5), (b"huge", REG, 1 << 40), (b"minus", REG, (1 << 64) - 2), (b"device", 0o20666, 0), (b"link", LNK, 0), (b"last", REG, 5)]
listed = 0
while True:
    size = struct.unpack(">I", get(4))[0]
    p = get(size)
    kind, id, rest = p[0], p[1:5], p[5:]
    if kind == 1: send(b"\2" + n4(3)); continue
    ok = lambda code: send(b"\x65" + id + n4(code) + s(b"") + s(b""))
    path = rest[4:4 + struct.unpack(">I", rest[:4])[0]] if len(rest) >= 4 else b""
    if kind == 16: send(b"\x68" + id + n4(1) + s(b"/top" if path in (b".", b"top") else b"/etc/shadow" if path.endswith(b"link") else path) + s(b"") + n4(0))
    elif kind == 7: send(b"\x69" + id + attrs(DIR if path == b"/top" else next((m for n, m, _ in names if path == b"/top/" + n), REG), next((z for n, _, z in names if path == b"/top/" + n), 5)))
    elif kind == 11: listed = 0; send(b"\x66" + id + s(b"h"))
    elif kind == 12:
        if mode == "endless": send(b"\x68" + id + n4(100) + b"".join(s(b"f%d" % (listed * 100 + i)) + s(b"") + attrs(REG) for i in range(100))); listed += 1
        elif mode == "count": send(b"\x68" + id + n4(0xffffffff) + s(b"x"))
        elif listed: ok(1)
        else: listed = 1; send(b"\x68" + id + n4(len(names)) + b"".join(s(n) + s(b"") + attrs(m, z) for n, m, z in names))
    elif kind == 3: open("FOLDER/opened", "ab").write(path + b"\n"); send(b"\x66" + id + s(b"h"))
    elif kind == 4: ok(0)
    elif kind == 5:
        off = struct.unpack(">Q", rest[5:13])[0]
        if mode == "more": send(b"\x67" + id + s(b"x" * 100000))
        elif mode == "none": send(b"\x67" + id + s(b""))
        elif mode == "wrongid": send(b"\x67" + n4(77777) + s(b"x"))
        elif mode == "big": os.write(1, n4(0x7fffffff)); time.sleep(60)
        elif mode == "silent": time.sleep(60)
        elif mode == "bytes": send(b"\x67" + id + s(b"hello"[off:off + 1])) if off < 5 else ok(1)
        elif mode == "write": send(b"\x65" + id)
        else: send(b"\x67" + id + s(b"hello"[off:])) if off < 5 else ok(1)
    else:
        open("FOLDER/changed", "ab").write(p + b"\n")
        if mode == "wodd": send(b"\x67" + id + s(b"x"))
        elif mode == "wsilent": time.sleep(60)
        elif mode == "wshort": send(b"\x65" + id)
        elif mode == "wid": send(b"\x65" + n4(77777) + n4(0) + s(b"") + s(b""))
        else: ok(4)
'''


def good(vm, server, folder):
    home, far = folder + "/home", f"far -p {server.port} {ME}@10.0.2.2"
    os.makedirs(home + "/docs/deep/er")
    os.makedirs(home + "/other")
    big = os.urandom(1000003) * 3
    files = {"docs/a.txt": b"hello from there\n", "docs/Καλημέρα.txt": "γειά\n".encode(), "docs/deep/er/x.py": b"print('ran there')\n", "docs/empty": b"", "docs/big": big, "other/secret": b"secret\n", "docs/closed": b"x"}
    for n, data in files.items():
        with open(f"{home}/{n}", "wb") as f:
            f.write(data)
    os.chmod(home + "/docs/closed", 0)
    for n, to in {"in": "deep/er", "out": "../other/secret", "outside": "../other", "gone": "nothing", "loop": "loop", "infile": home + "/docs/a.txt"}.items():
        os.symlink(to, f"{home}/docs/{n}")
    os.mkfifo(home + "/docs/pipe")
    for i in range(300):
        open(f"{home}/other/n{i:03}", "w").close()

    out = vm.run("far") + vm.run("far x") + vm.run("far a@b c d") + vm.run("far -p 0 a@b") + vm.run(f"{far}: ..") + vm.run(f"{far}: log") + vm.run("far -d nope") + vm.run("far --help")
    check("far: mistakes in the line", all(t in out for t in ("No folder of another", "which folder?", "use: far", "from 1 to 65535", "give it another name", "there is no /far/nope", "nothing can be changed")), out)
    vm.send(far + ":docs")
    out = answer(vm, "(yes/no) ", "yes") + vm.prompt()
    check("far: connects, and the shell goes on", "/far/docs is " in out and "only to read" in out, out)
    t = time.time()
    out = vm.run("ls /far/docs").encode("latin1").decode()
    check("far: the list", all(t in out for t in ("folder  deep/", "folder  in/", "a.txt", "infile", "Καλημέρα.txt", "3000009", "closed")) and not re.search(r"\b(out|outside|gone|loop|pipe)\b", out), out)
    out = vm.run("cat /far/docs/a.txt") + vm.run("cat /far/docs/Καλημέρα.txt").encode("latin1").decode() + vm.run("cat /far/docs/in/x.py") + vm.run("cat /far/docs/infile") + vm.run("wc /far/docs/empty")
    check("far: files", out.count("hello from there") == 2 and "γειά" in out and "ran there" in out, out)
    out = vm.run("cat /far/docs/out") + vm.run("cat /far/docs/outside/secret") + vm.run("cat /far/docs/../../etc/hostname") + vm.run("cat /far/other") + vm.run("cat /far/docs/closed") + vm.run("cat /far/docs/pipe")
    check("far: only the chosen folder", "secret\r" not in out.replace("/secret\r", "") and out.count("no such file") >= 4 and re.search("closed: not allowed|Permission", out), out)
    t = time.time()
    out = vm.run("cp /far/docs/big /home/big") + vm.run("python -c \"import hashlib; print(hashlib.sha256(open('/home/big','rb').read()).hexdigest())\"")
    check(f"far: a file of 3 MB ({time.time() - t:.1f} s)", hashlib.sha256(big).hexdigest() in out, out)
    out = vm.run("""python -c "f=open('/far/docs/big','rb'); f.seek(2000000); a=f.read(10); f.seek(5); b=f.read(3); f.seek(-4,2); print(a.hex(), b.hex(), f.read().hex())" """)
    check("far: anywhere in a file", f"{big[2000000:2000010].hex()} {big[5:8].hex()} {big[-4:].hex()}" in out, out)
    out = vm.run("python /far/docs/deep/er/x.py") + vm.run("cd /far/docs/deep") + vm.run("ls") + vm.run("cd /") + vm.run("cp -r /far/docs/deep /home/deep") + vm.run("cat /home/deep/er/x.py") + vm.run("sort < /far/docs/a.txt") + vm.run("find /far/docs -name x.py")
    check("far: in the shell and its programs", out.count("ran there") >= 2 and "folder  er/" in out and "hello from there" in out and "/far/docs/deep/er/x.py" in out, out)
    with open(home + "/docs/a.txt", "w") as f:
        f.write("changed there\n")
    time.sleep(3.5)
    check("far: what changes there is seen", "changed there" in vm.run("cat /far/docs/a.txt"))

    # Nothing can be changed
    before = {n: os.stat(f"{home}/{n}").st_mtime_ns for n in files}
    vm.put("/home/w.py", """import os, shutil, planpi
def t(name, f):
    try: print(name, 'DID', f())
    except OSError as e: print(name, type(e).__name__)
    except Exception as e: print(name, e)
D = '/far/docs/'
t('w', lambda: open(D + 'a.txt', 'w'))
t('a', lambda: open(D + 'a.txt', 'a'))
t('new', lambda: open(D + 'new', 'w'))
t('x', lambda: open(D + 'new', 'x'))
t('r+', lambda: open(D + 'a.txt', 'r+').write('z'))
t('rm', lambda: os.remove(D + 'a.txt'))
t('mkdir', lambda: os.mkdir(D + 'dir'))
t('rmdir', lambda: os.rmdir(D + 'deep'))
t('top', lambda: os.rmdir('/far/docs'))
t('tree', lambda: shutil.rmtree('/far/docs/deep'))
t('ren', lambda: os.rename(D + 'a.txt', D + 'b.txt'))
t('out', lambda: os.rename(D + 'a.txt', '/home/b.txt'))
t('in', lambda: os.rename('/home/w.py', D + 'w.py'))
t('move', lambda: os.rename('/far/docs', '/far/x'))
t('replace', lambda: planpi.replace(D + 'a.txt', None, 'x'))
""")
    for who, out in ("a program", vm.run("python /home/w.py")), ("the administrator", vm.admin("python /home/w.py")):
        lines = re.findall(r"^(w|a|new|x|r\+|rm|mkdir|rmdir|top|tree|ren|out|in|move|replace) (.*)\r$", out, re.M)
        check(f"far: {who} changes nothing there", len(lines) == 15 and "DID" not in out and out.count("PermissionError") >= 13, out)
    out = vm.run("write /far/docs/a.txt x") + vm.run("rm /far/docs/a.txt") + vm.run("mkdir /far/docs/m") + vm.run("echo x > /far/docs/a.txt") + vm.run("mv /home/w.py /far/docs")
    check("far: nor does the shell", before == {n: os.stat(f"{home}/{n}").st_mtime_ns for n in files} and "w.py" in vm.run("ls /home"), out)

    # Several
    out = vm.run(far + ":other two") + vm.run("far") + vm.run(far + ":docs")
    check("far: several, with names", "/far/two is" in out and re.search(r"/far/docs +\S+@10\.0\.2\.2:\S+/docs \(port \d+\)", out) and "there is a /far/docs already" in out, out)
    t = time.time()
    out = vm.run("ls /far/two")
    check(f"far: a folder with 300 files ({time.time() - t:.1f} s)", out.count(" n") == 300 and "secret" in out, out[-500:])


def saving(vm, server, folder):
    """With -w: into its own folder, next to one that must stay as it is."""
    work, out_there = folder + "/home/work", folder + "/home/outside"
    os.makedirs(work + "/sub/deep")
    os.makedirs(out_there)
    for n, data in {"work/a.txt": "old text, quite long\n", "work/sub/b.txt": "b\n", "work/sub/deep/c.txt": "c\n", "work/ro": "ro\n", "outside/keep": "keep\n"}.items():
        with open(f"{folder}/home/{n}", "w") as f:
            f.write(data)
    os.chmod(work + "/ro", 0o444)
    os.chmod(work + "/a.txt", 0o640)
    os.mkdir(work + "/closed")
    for n, to in {"sub/link": "../real", "leads-out": "../outside", "new-outside": "../outside/new", "filelink": "real/in.txt"}.items():
        os.symlink(to, f"{work}/{n}")
    os.mkdir(work + "/real")
    with open(work + "/real/in.txt", "w") as f:
        f.write("in\n")
    os.chmod(work + "/closed", 0o555)

    def there(name, mode="r"):
        with open(f"{work}/{name}", mode) as f:
            return f.read()
    out = vm.run(f"far -w -p {server.port} {ME}@10.0.2.2:work") + vm.run("far")
    check("far -w: says so", "and can be changed" in out and re.search(r"/work \(port \d+\) \(can be changed\)", out) and not re.search(r"/docs \(port \d+\) \(can", out), out)
    out = vm.run("write /far/work/w.txt one") + vm.run("echo two >> /far/work/w.txt") + vm.run("echo x > /far/work/a.txt") + vm.run("mkdir /far/work/made") + vm.run("cat /far/work/w.txt")
    check("far -w: the shell saves", there("w.txt") == "one\ntwo\n" and there("a.txt") == "x\n" and os.path.isdir(work + "/made") and re.search("one\r?\n.*two", out, re.S), (there("w.txt"), out))
    check("far -w: the file stays the same one", os.stat(work + "/a.txt").st_mode & 0o777 == 0o640)
    vm.put("/home/w2.py", """import os, planpi, shutil
from pathlib import Path
def t(name, f):
    try: print(name, 'DID', f())
    except OSError as e: print(name, type(e).__name__, e.errno)
    except Exception as e: print(name, type(e).__name__, e)
D = '/far/work/'
def many():
    with open(D + 'lines', 'w') as f:
        for i in range(200): f.write(f'line {i}\\n')
        a = f.tell()
    return a, os.stat(D + 'lines').st_size
def middle():
    with open(D + 'lines', 'r+') as f:
        f.seek(5); f.write('X'); f.seek(0); a = f.readline()
        f.truncate(10); f.seek(0, 2)
        return a, f.tell(), os.stat(D + 'lines').st_size
def longer():
    with open(D + 'lines', 'r+b') as f: f.truncate(20)
    return open(D + 'lines', 'rb').read()
def add():
    with open(D + 'lines', 'ab') as f: f.write(b'end'); f.write(b'!'); return f.tell()
def excl():
    open(D + 'x', 'x').close(); return os.stat(D + 'x').st_size
t('many', many); t('middle', middle); t('longer', longer); t('add', add); t('excl', excl); t('excl2', excl)
t('greek', lambda: Path(D + 'Καλημέρα κόσμε.txt').write_text('γειά'))
t('replace', lambda: planpi.replace(D + 'x', None, 'new'))
t('compare', lambda: planpi.replace(D + 'x', 'new', 'newer'))
t('append', lambda: planpi.append(D + 'x', '+'))
t('rename', lambda: os.rename(D + 'x', D + 'made/y'))
t('over', lambda: os.rename(D + 'made/y', D + 'lines'))
t('content', lambda: open(D + 'lines').read())
t('overdir', lambda: os.rename(D + 'lines', D + 'made'))
t('intoitself', lambda: os.rename(D + 'sub', D + 'sub/deep/x'))
t('else', lambda: os.rename(D + 'lines', '/home/lines'))
t('home', lambda: os.rename('/home/w2.py', D + 'w2.py'))
t('docs', lambda: os.rename(D + 'lines', '/far/docs/lines'))
t('ro', lambda: open(D + 'ro', 'w'))
t('closed', lambda: open(D + 'closed/new', 'w'))
t('nofolder', lambda: open(D + 'no/new', 'w'))
t('dir', lambda: open(D + 'made', 'w'))
t('mkdir', lambda: os.mkdir(D + 'made'))
t('rmdirfull', lambda: os.rmdir(D + 'sub'))
t('rmdirfile', lambda: os.rmdir(D + 'lines'))
t('rmfolder', lambda: os.remove(D + 'made'))
t('none', lambda: os.remove(D + 'none'))
t('top', lambda: os.rmdir('/far/work'))
t('toptree', lambda: os.rename('/far/work', '/far/work2'))
t('out', lambda: open(D + 'leads-out/new', 'w'))
t('newout', lambda: open(D + 'new-outside', 'w'))
t('newout2', lambda: os.mkdir(D + 'new-outside'))
t('dots', lambda: open(D + '../outside/new', 'w'))
t('link', lambda: Path(D + 'filelink').write_text('through'))
t('vialink', lambda: os.remove(D + 'sub/link/in.txt'))
""")
    text = vm.run("python /home/w2.py").replace("\r", "")
    got = dict(re.findall(r"^(\w+) (.*)$", text, re.M))
    want = {"many": "DID (1690, 1690)", "middle": "DID ('line X\\n', 10, 10)", "longer": "DID b'line X\\nlin" + "\\x00" * 10 + "'", "add": "DID 24", "excl": "DID 0", "excl2": "FileExistsError 17", "greek": "DID 4",
            "replace": "DID True", "compare": "OSError 95", "append": "DID None", "rename": "DID None", "over": "DID None", "content": "DID new+", "overdir": "FileExistsError 17", "intoitself": "OSError 22", "else": "OSError 18", "home": "OSError 18",
            "docs": "PermissionError 13", "ro": "PermissionError 13", "closed": "PermissionError 13", "nofolder": "FileNotFoundError 2", "dir": "IsADirectoryError 21", "mkdir": "FileExistsError 17", "rmdirfull": "OSError 39",
            "rmdirfile": "NotADirectoryError 20", "rmfolder": "IsADirectoryError 21", "none": "FileNotFoundError 2", "top": "PermissionError 13", "toptree": "PermissionError 13", "newout": "PermissionError 13", "newout2": "PermissionError 13",
            "link": "DID 7", "vialink": "PermissionError 13"}
    wrong = {n: (got.get(n), w) for n, w in want.items() if got.get(n) != w}
    check("far -w: what programs do", not wrong, (wrong, text))
    check("far -w: is there", there("lines") == "new+" and there("Καλημέρα κόσμε.txt") == "γειά" and there("real/in.txt") == "through" and os.path.islink(work + "/filelink"), os.listdir(work))
    check("far -w: nothing outside, also through links", os.listdir(out_there) == ["keep"] and there("ro") == "ro\n" and "DID" not in got["out"] + got["dots"], os.listdir(out_there))

    big = os.urandom(700001) * 3
    with open(folder + "/home/docs/big2", "wb") as f:
        f.write(big)
    t = time.time()
    out = vm.run("cp /far/docs/big2 /home/big2") + vm.run("cp /home/big2 /far/work/big")
    check(f"far -w: 2 MB from there and back ({time.time() - t:.1f} s)", there("big", "rb") == big, out)
    out = vm.run("cp /far/work/big /far/work/big3") + vm.run("cmp /far/work/big3 /home/big2") + vm.run("cp -r /far/work/sub /home/sub2") + vm.run("cp -r /home/sub2 /far/work/sub3")
    check("far -w: copies there", there("big3", "rb") == big and there("sub3/deep/c.txt") == "c\n" and there("sub3/link/in.txt") == "through" and not os.path.islink(work + "/sub3/link"), out)
    out = vm.run("mv /home/big2 /far/work/moved") + vm.run("mv /far/work/moved /home/back") + vm.run("mv /far/work/sub3 /home/sub4") + vm.run("cat /home/sub4/deep/c.txt") + vm.run("ls /home")
    check("far -w: mv between two computers", not os.path.exists(work + "/moved") and not os.path.exists(work + "/sub3") and "big2" not in out.split("ls /home")[1] and "2100003" in out and "\nc\r" in out, out)
    t = time.time()
    vm.run("""python -c "f=open('/far/work/small','w'); [f.write('x') for i in range(500)]" """)
    check(f"far -w: 500 small pieces ({time.time() - t:.1f} s)", there("small") == "x" * 500)
    with open(work + "/lines", "a") as f:       # somebody else, just now
        f.write("[theirs]")
    vm.run("""python -c "f=open('/far/work/lines','a'); f.write('[ours]')" """)
    check("far -w: at the end means at the end", there("lines") == "new+[theirs][ours]", there("lines"))

    # Deleting
    out = vm.run("rm /far/work/sub") + vm.run("rm /far/work/ro2") + vm.run("rm /far/work/big3")
    check("far -w: rm wants -r for a full folder", "not empty" in out and os.path.isdir(work + "/sub") and not os.path.exists(work + "/big3"), out)
    out = vm.run("rm -r /far/work/sub")
    check("far -w: rm -r removes a link, not what it leads to", not os.path.exists(work + "/sub") and there("real/in.txt") == "through", out)
    os.makedirs(work + "/tree/a/b")
    os.symlink("../../real", work + "/tree/a/link")
    open(work + "/tree/a/b/f", "w").close()
    out = vm.run("""python -c "import shutil; shutil.rmtree('/far/work/tree')" """)
    check("far -w: so does shutil.rmtree", not os.path.exists(work + "/tree") and there("real/in.txt") == "through", out)
    os.makedirs(work + "/tree/a")
    os.symlink("../../../outside", work + "/tree/a/hidden")
    out = vm.run("rm -r /far/work/tree")
    check("far -w: what can't be seen is never removed", os.path.islink(work + "/tree/a/hidden") and os.listdir(out_there) == ["keep"] and "not empty" in out, out)
    out = vm.run("rm -r /far/work")
    check("far -w: nor the folder itself", os.path.exists(work + "/real/in.txt") and "not allowed" in out, out)

    # Who may
    vm.put("/home/r3.py", "import sys\nfor p in sys.argv[1:]:\n    try: open(p, 'a').write('+'); print(p, 'SAVED')\n    except OSError as e: print(p, type(e).__name__)\n")
    vm.admin("mkdir /limits/home")
    for rule, may in ("write: /far", False), ("read: /far/work", False), ("write: /far/work", True), ("write: /far/docs", False):
        vm.admin(f"echo 'read: /lib /home/r3.py' > /limits/home/r3.py")
        vm.admin(f"echo '{rule}' >> /limits/home/r3.py")
        out = vm.run("python /home/r3.py /far/work/who /far/docs/who")
        check(f"far -w: a limited program with {rule}", ("work/who SAVED" in out) == may and "docs/who SAVED" not in out, out)
    vm.admin("rm /limits/home/r3.py")
    for how, may in ("", True), (" read", False):
        vm.put("/home/spaces/s", f"/lib: /lib read\n/w: /far/work{how}\neverything else: hidden\nlimits: yes\n")
        out = vm.run("space s /home/r3.py /w/inspace /far/work/inspace")
        check(f"far -w: in a space, '/w: /far/work{how}'", ("/w/inspace SAVED" in out) == may and "/far/work/inspace SAVED" not in out, out)
    vm.admin("cp /limits/everyone /home/everyone")
    vm.admin("echo 'read: /far/work' >> /limits/everyone")
    out = vm.run("python /home/r3.py /far/work/who")
    check("far -w: only the administrator, if /limits/everyone says so", "SAVED" not in out and "SAVED" in vm.admin("python /home/r3.py /far/work/who"), out)
    vm.admin("cp /home/everyone /limits/everyone")

    # What the editors rely on
    vm.put("/home/st.py", """import sys, time
from saving import stamp
import admin
p = '/far/work/ed.txt'
print('none', stamp(p) == 0)
admin.write(p, 'first'); a = stamp(p)
admin.write('/far/work/other', 'x'); print('same', a == stamp(p))
print('ready'); sys.stdin.readline()
print('changed', a != stamp(p))
try: admin.write('/far/docs/ed.txt', 'x')
except PermissionError as e: print('refused', e)
""")
    vm.send("python /home/st.py")
    out = vm.wait("ready")
    with open(work + "/ed.txt", "w") as f:
        f.write("somebody else's")
    time.sleep(3.5)
    vm.send("")
    out += vm.prompt()
    check("far -w: editors notice what others change", all(t in out for t in ("none True", "same True", "changed True", "refused its computer")), out)


def rights(vm):
    vm.put("/home/r.py", "import os, sys, planpi\nfor p in sys.argv[1:]:\n    try: print(p, 'IS', sorted(os.listdir(p))[:3] if os.path.isdir(p) else open(p).read().strip())\n    except OSError as e: print(p, type(e).__name__)\n"
           "try: print('serve', planpi.serve('mine'))\nexcept Exception as e: print(e)\ntry:\n    open('/home/out/saved', 'w').write('x'); print('saved')\nexcept OSError as e: print('save', type(e).__name__)\n")
    vm.run("mkdir /home/out")
    out = vm.run("python /home/r.py /far/docs/a.txt")
    check("far: no other program can serve a folder", "IS changed" in out and "serve None" in out, out)
    vm.admin("mkdir /limits/home")
    for rule, sees in ("/far", False), ("/far/docs", True), ("/far/docs/deep", False), ("/home", False):
        vm.admin(f"echo 'read: /lib /home/r.py {rule}' > /limits/home/r.py")
        out = vm.run("python /home/r.py /far/docs/a.txt /far/two/secret")
        check(f"far: a limited program with {rule}", ("IS changed" in out) == sees and "IS secret" not in out, out)
    vm.admin("rm /limits/home/r.py")
    vm.admin("cp /limits/everyone /home/everyone")
    vm.admin("echo 'hide: /far/two' >> /limits/everyone")
    out = vm.run("python /home/r.py /far/docs/a.txt /far/two/secret") + vm.run("ls /far/two") + vm.run("cat /far/two/secret")
    check("far: hidden for everyone", "IS changed" in out and "secret\r" not in out.replace("two/secret\r", ""), out)
    vm.admin("cp /home/everyone /limits/everyone")

    def space(text, line="/home/r.py /data/x.py /data /far/docs/a.txt /far/two/secret /far /"):
        vm.put("/home/spaces/f", text)
        return vm.run("space f " + line)
    out = space("/data: /far/docs/deep/er\n/data/lib: /lib\n")
    check("far: as another name in a space", "/data/x.py IS print" in out and "/data IS ['lib', 'x.py']" in out and "saved" in out, out)
    out = space("/lib: /lib read\n/data: /far/docs/deep/er read\n/home/out: /home/out\neverything else: hidden\nlimits: yes\n")
    check("far: in a space with limits, only what is listed", "/data/x.py IS print" in out and "/data IS ['x.py']" in out and "/far/docs/a.txt FileNotFound" in out and "secret FileNotFound" in out
          and "/ IS ['data', 'home', 'lib']" in out and "saved" in out, out)
    out = space("/lib: /lib read\n/far/docs: /far/docs\neverything else: hidden\nlimits: yes\n")
    check("far: and nothing can be saved there", "/far IS ['docs']" in out and "/far/docs/a.txt IS changed" in out and "save " in out, out)
    out = space("/lib: /lib read\n/x: /far/nobody\neverything else: hidden\nlimits: yes\n") + space("/lib: /lib read\n/x: /far\neverything else: hidden\nlimits: yes\n")
    check("far: not all of /far, or what isn't there", " IS " not in out, out)


def lost(vm, server, folder):
    sessions = subprocess.run(["pgrep", "-P", str(server.p.pid)], capture_output=True, text=True).stdout.split()
    server.close()
    for p in sessions:
        subprocess.run(["pkill", "-9", "-P", p])
        try:
            os.kill(int(p), 9)
        except OSError:
            pass
    time.sleep(4)
    t = time.time()
    out = vm.run("cat /far/docs/a.txt") + vm.run("ls /far/docs") + vm.run("python -c \"open('/far/docs/a.txt')\"")
    check(f"far: an error when the connection is lost ({time.time() - t:.1f} s)", "changed there" not in out and "Errno 5" in out and time.time() - t < 30, out)
    with open(folder + "/home/work/a.txt", "w") as f:
        f.write("before\n")
    out = vm.run("echo lost > /far/work/a.txt") + vm.run("rm /far/work/a.txt")
    check("far -w: saving fails then", out.count("reached") == 2, out)
    port = server.port
    again = subprocess.Popen([SSHD, "-D", "-e", "-f", f"{folder}/conf-{port}"], stderr=subprocess.DEVNULL)
    try:
        time.sleep(6)
        out = vm.run("cat /far/docs/a.txt")
        check("far: and it comes back by itself", "changed there" in out, out)
        out = vm.run("cat /far/work/a.txt")
        check("far -w: what failed isn't done later", "before" in out, out)
        vm.run("echo after > /far/work/a.txt")
        with open(folder + "/home/work/a.txt") as f:
            check("far -w: and saving works again", f.read() == "after\n")
        time.sleep(4)
        os.kill(again.pid, signal.SIGSTOP)
        all_ = subprocess.run(["pgrep", "-P", str(again.pid)], capture_output=True, text=True).stdout.split()
        all_ += [q for p in all_ for q in subprocess.run(["pgrep", "-P", p], capture_output=True, text=True).stdout.split()]
        for p in all_:
            try:
                os.kill(int(p), signal.SIGSTOP)
            except OSError:
                pass
        for what, line in ("the shell", "cat /far/docs/a.txt"), ("a program", "python /home/r.py /far/docs/a.txt"):
            vm.send(line)
            time.sleep(3)
            t = time.time()
            vm.keys("ctrl-c")
            out = vm.prompt()
            check(f"far: Ctrl-C doesn't wait for the server, in {what}", time.time() - t < 3 and "changed" not in out, out)
        t = time.time()
        vm.send("cat /far/docs/deep/er/x.py")
        out = vm.wait("planpi:", 60) + vm.wait("> ")
        check(f"far: a server that doesn't answer ({time.time() - t:.0f} s)", "ran there" not in out and time.time() - t < 45, out)
        check("far: the rest goes on", "hi" in vm.run("echo hi"))
        for p in all_:
            try:
                os.kill(int(p), signal.SIGCONT)
            except OSError:
                pass
        os.kill(again.pid, signal.SIGCONT)
    finally:
        again.send_signal(signal.SIGCONT)       # one that is stopped wouldn't end
        again.terminate()
        again.wait()


def ends(vm):
    out = vm.run("far -d docs") + vm.run("far -d two") + vm.run("far -d work")
    time.sleep(2)
    out = vm.run("ls /far") + vm.run("far") + vm.run("ps")
    check("far: -d ends it", "docs" not in out and "two" not in out and "work" not in out and "No folder" in out and "far" not in out.split("PID")[1], out)


def liar(vm, server, folder):
    def serve(mode):
        with open(folder + "/mode", "w") as f:
            f.write(mode)
        return vm.run(f"far -p {server.port} {ME}@10.0.2.2:top bad")

    def end():
        vm.run("far -d bad")
        for _ in range(30):
            if "bad" not in vm.run("ls /far"):
                return
            time.sleep(0.5)
        check("far: a liar's folder can be ended", False)
    with open(folder + "/liar.py", "w") as f:
        f.write(LIAR.replace("FOLDER", folder))
    os.chmod(folder + "/liar.py", 0o755)
    out = serve("usual")
    if "/far/bad is" not in out:
        out += vm.prompt() if "(yes/no)" in out else ""
    out += vm.run("ls -a /far/bad")
    names = re.findall(r"^\s*\S+\s+(\S.*?)\r$", out.split("ls -a /far/bad")[1], re.M)
    check("far: a server's odd names aren't there", sorted(n.strip() for n in names) == ["good", "huge", "last", "minus"], (names, out))
    out = vm.run("cat /far/bad/good") + vm.run("cat /far/bad/link") + vm.run("cat /far/bad/huge") + vm.run("cp /far/bad/minus /home/m") + vm.run("cat /far/bad/../../x")
    with open(folder + "/opened", "rb") as f:
        opened = set(f.read().split(b"\n")) - {b""}
    check("far: it can't say what is opened, or sizes that do harm", "hello" in out and opened == {b"/top/good"} and "Traceback" not in out, (opened, out))
    end()
    for mode in "bytes", "more", "none", "wrongid", "big", "silent", "write", "endless", "count":
        out = serve(mode)
        t = time.time()
        vm.send("ls /far/bad" if mode in ("endless", "count") else "cat /far/bad/good")
        out += vm.wait("planpi:", 90) + vm.wait("> ")
        check(f"far: a liar: {mode} ({time.time() - t:.0f} s)", "/far/bad is" in out and ("hello" in out) == (mode == "bytes") and "Traceback" not in out and "PANIC" not in out, out[-1500:])
        end()
    check("far: never asks to change something", not os.path.exists(folder + "/changed"))
    for mode in "usual", "wodd", "wsilent", "wshort", "wid":
        with open(folder + "/mode", "w") as f:
            f.write(mode)
        out = vm.run(f"far -w -p {server.port} {ME}@10.0.2.2:top bad")
        t = time.time()
        vm.send("echo x >> /far/bad/good")
        out += vm.wait("planpi:", 90) + vm.wait("> ")
        check(f"far -w: a liar: {mode} ({time.time() - t:.0f} s)", re.search("refused|be reached|cannot write", out) and "PANIC" not in out and "Traceback" not in out and "still" in vm.run("echo still"), out[-1500:])
        if mode == "usual":
            out = vm.run("rm /far/bad/last") + vm.run("mkdir /far/bad/m") + vm.run("mv /far/bad/last /far/bad/n") + vm.run("rm -r /far/bad/minus")
            check("far -w: a server that refuses everything", out.count("refused") == 2 and out.count("exists already") == 2, out)      # it says that every name exists
        end()
    with open(folder + "/changed", "rb") as f:
        asked = [p for p in f.read().split(b"\n") if p]
    check("far -w: only ever asks about that folder", asked and not any(b"/etc" in p or b".." in p for p in asked), asked[:20])


def in_windows(vm, server, home):
    from desktop import Mouse
    vm.admin("rm /home/ssh/known")
    vm.run("desktop")
    time.sleep(2)
    Mouse(vm)

    def until(title, pattern, line, tries=60):
        for _ in range(tries):
            out = vm.admin(line).replace("\r", "")
            if re.search(pattern, out, re.S):
                break
            time.sleep(0.3)
        check("far: " + title, re.search(pattern, out, re.S), out)
    vm.run("/apps/SSH.py &")
    until("the window", r"Its files", "cat /windows/SSH/files/contents")

    def fill(target, folder):
        vm.put("/home/try.py", f"from window import change\nimport planpi\nchange('/windows/SSH/target', '{target}')\nchange('/windows/SSH/folder', '{folder}')\nplanpi.append('/windows/SSH/events', 'click files\\n')\n")
        vm.run("python /home/try.py")
    fill(f"{ME}@10.0.2.2:{server.port}", "docs")
    question = "'/windows/Files of another computer/"
    until("asks about the server's key in a window", r"SHA256:.*right server", "cat '/windows/ssh/a text/contents'")
    time.sleep(0.5)
    vm.keys("y", "e", "s", "ret")
    until("a file manager with the folder", r"/far/docs", "cat /windows/Files/contents")
    check("far: from the desktop", "a.txt" in vm.run("ls /far/docs"))
    vm.run("/apps/SSH.py &")
    until("the window for saving", r"Only read", "cat /windows/SSH/changes/contents")
    vm.put("/home/toggle.py", "import planpi\nplanpi.append('/windows/SSH/events', 'click changes\\n')\n")
    vm.run("python /home/toggle.py")
    until("its button", r"Read and save", "cat /windows/SSH/changes/contents")
    fill(f"{ME}@10.0.2.2:{server.port}", "docs")
    until("a second folder, for saving", r"/far/docs-2", "cat '/windows/Files 2/contents' /windows/Files/contents")
    with open(home + "/docs/a.txt", "w") as f:
        f.write("text\n")
    time.sleep(3.5)                             # until then the old size may be known here, and the editor would ask, as it should
    vm.run("/apps/editor.py /far/docs-2/a.txt &")
    until("the editor", r"Editor|a.txt", "cat /windows/Editor/contents")
    time.sleep(1)
    for typed in "one", "two":                  # twice: its own change isn't one of somebody else
        vm.keys(*typed, "ctrl-s")
        for _ in range(40):
            with open(home + "/docs/a.txt") as f:
                text = f.read()
            if typed in text:
                break
            time.sleep(0.25)
        check(f"far -w: the editor saves '{typed}'", text == {"one": "onetext\n", "two": "onetwotext\n"}[typed], text)
    with open(home + "/docs/a.txt", "w") as f:
        f.write("theirs\n")
    time.sleep(3.5)
    vm.keys("x", "ctrl-s")
    until("the editor asks before it replaces what others wrote", r"changed by another program", "cat '/windows/Editor 2/a text/contents' '/windows/Editor/a text/contents'")
    with open(home + "/docs/a.txt") as f:
        check("far -w: and has not done it yet", f.read() == "theirs\n")
    vm.keys("esc")
    vm.run("/apps/SSH.py &")
    until("the window again", r"Its files", "cat /windows/SSH/files/contents")
    fill(f"{ME}@10.0.2.2:{server.port}", "nowhere")
    until("says what is wrong", r"There is no folder nowhere", f"cat {question}a text/contents'")
    vm.keys("ret")
    until("and the window stays", r"didn't work", "cat /windows/SSH/note/contents")


def far(kernel):
    if not SSHD or not SFTP:
        print("      there is no sshd with sftp here: far isn't tested")
        return
    with tempfile.TemporaryDirectory() as folder:
        os.mkdir(folder + "/home")
        with open(folder + "/run", "w") as f:       # it sees nothing of the real home
            f.write(f"#!/bin/bash\nexport HOME={folder}/home\ncd $HOME\nexec /bin/bash --norc --noprofile -c \"$SSH_ORIGINAL_COMMAND\"\n")
        os.chmod(folder + "/run", 0o755)
        servers = [Real(folder, "ed25519", f"Subsystem sftp {s}") for s in (SFTP, folder + "/liar.py", SFTP)]
        vm = VM(kernel, "128M", usual=True, extra=["-nic", "user,model=e1000"])
        try:
            time.sleep(3)
            vm.send("ssh-keygen")
            out = answer(vm, "none: ", "") + vm.prompt()
            with open(folder + "/authorized", "w") as f:
                f.write(re.search(r"ssh-ed25519 \S+ planpi", out)[0] + "\n")
            good(vm, servers[0], folder)
            saving(vm, servers[0], folder)
            rights(vm)
            lost(vm, servers[0], folder)
            ends(vm)
            vm.run("echo > /dev/null")
            with open(folder + "/mode", "w") as f:
                f.write("usual")
            with open(folder + "/liar.py", "w") as f:
                f.write(LIAR.replace("FOLDER", folder))
            os.chmod(folder + "/liar.py", 0o755)
            vm.send(f"far -p {servers[1].port} {ME}@10.0.2.2:top first")
            answer(vm, "(yes/no) ", "yes")
            vm.prompt()
            vm.run("far -d first")
            liar(vm, servers[1], folder)
            in_windows(vm, servers[2], folder + "/home")
        finally:
            vm.close()
            for s in servers:
                if s.p.poll() is None:
                    s.close()


if __name__ == "__main__":
    far(sys.argv[1])
