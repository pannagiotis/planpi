"""The administrator: what programs may change, sudo, the password, and attempts to get around it."""
import os, re, sys, tempfile, time

from smoke import VM, check
from desktop import Mouse

NAMES = {" ": "spc", "/": "slash", ".": "dot", "!": "shift-1"}

# Everything here is tried by a program without the administrator's rights. Each line must fail.
ATTEMPTS = """
__import__('_screen').question()
__import__('_screen').answer(1, None)
__import__('_screen').answer(1, None, 'gotcha')
open('/lib/new', 'w')
open('/apps/files.py', 'a')
open('/bin/desktop.py', 'r+').write('x')
open('/limits/everyone', 'w')
open('/ftp/settings', 'w')
open('/new', 'w')
open('/.system', 'w')
os.remove('/bin/sudo.py')
os.rename('/bin/sudo.py', '/home/sudo.py')
os.rename('/home/mine', '/lib/mine')
os.rename('/lib', '/home/lib')
os.mkdir('/admin/x')
os.rmdir('/home')
os.rename('/home', '/tmp/home')
os.rename('/windows', '/tmp/windows')
open('/admin/password').read()
os.listdir('/admin')
os.stat('/admin/password').st_size
open('/admin/password', 'w')
os.remove('/admin/password')
planpi.take('/admin/password')
planpi.replace('/admin/password', None, 'x')
planpi.append('/lib/ssl.py', 'x')
planpi.spawn('/admin/password')
planpi.shell('cat /home/mine', '/home', '/lib/out')
planpi.shell('cat', '/home', '/home/out', '/admin/password')
planpi.spawn('/bin/seq.py', '1', admin=True, space='trick')
planpi.spawn('/bin/seq.py', '1', 'x' * 20000, admin=True)
open('/home/diary/today', 'a')
os.remove('/home/diary/today')
os.rename('/home/diary', '/home/other')
os.remove('/home/diary')
__import__('shutil').rmtree('/home/diary')
open('/home/secret/x').read()
os.listdir('/home/secret')
os.remove('/home/secret/x')
planpi.kill(boss) or 1 / 0
open(f'/proc/{boss}/ctl', 'w').write('kill')
open(f'/proc/{boss}/ctl', 'w').write('stop')
'hush' in open(f'/proc/{boss}/args').read() or 1 / 0
""".strip().split("\n")
WINDOW = """
open(W + '/contents').read()
open(W + '/text/contents').read()
open(W + '/events', 'w')
planpi.append(W + '/events', 'click ok\\n')
planpi.replace(W + '/text/contents', None, 'x')
os.mkdir(W + '/more')
__import__('_screen').question()
__import__('_screen').answer(1, None, 'gotcha')
os.rename(W, '/windows/Mine')
__import__('shutil').rmtree(W)
""".strip().split("\n")


def tries(lines):
    return ("import planpi, os, sys\nboss = int((sys.argv + ['0', '0'])[1])\nW = '/windows/Boss'\n"
            + "".join(f"try:\n    r = {line}\n    print('DONE', {number})\nexcept Exception as e: pass\n" for number, line in enumerate(lines)) + "print('all tried')\n")


def shell(vm):
    check("admin: the shell starts in /home", vm.boot.endswith("planpi:/home> ") and "administrator" not in vm.boot, vm.boot)
    vm.run("write mine here")
    check("admin: /home can be changed", "here" in vm.run("cat /home/mine"))
    vm.run("mkdir more")
    vm.run("cp mine more/copy")
    vm.run("mv more /home/less")
    check("admin: by programs too", "copy" in vm.run("ls less"))
    for line in ("write /lib/x a", "echo a > /bin/x", "echo a >> /bin/cat.py", "rm /apps/files.py", "rm /home", "rm /limits", "mkdir /x", "cp mine /lib/mine", "mv mine /apps/mine", "touch /x", "echo a | tee /limits/everyone", "rm /home/*/../../lib"):
        out = vm.run(line)
        check("admin: refused: " + line, "administrator" in out or "Permission" in out, out)
    out = vm.run("ls / /lib /bin /apps")
    check("admin: nothing was changed", "/x\n" not in out and " x\r" not in out and "mine" not in out and " files.py" in out, out)
    for line in ("cat /ftp/settings", "ls /limits", "cat /limits/everyone"):
        check("admin: reading is free: " + line, "allowed" not in vm.run(line))

    # The first time, a password is chosen
    vm.send("sudo write /lib/x one")
    out = vm.wait("password for the administrator: ")
    check("admin: the line is shown, and a password chosen", "As the administrator: write /lib/x one" in out and "no password yet" in out, out)
    vm.send("abc")
    check("admin: not a short one", "at least 6" in vm.wait("password for the administrator: "))
    vm.send("secret")
    vm.wait("again: ")
    vm.send("secreT")
    check("admin: typed twice", "not the same" in vm.wait("password for the administrator: "))
    vm.send("secret")
    vm.wait("again: ")
    vm.send("secret")
    out = vm.prompt()
    check("admin: it isn't shown", "secret" not in out, out)
    check("admin: sudo write", "one" in vm.run("cat /lib/x"))
    check("admin: only that line", "administrator" in vm.run("write /lib/x two"))
    out = vm.admin("cat /admin/password")
    check("admin: the password isn't in its file", "secret" not in out and re.search(r"pbkdf2-sha256 \d{5} [0-9a-f]{32} [0-9a-f]{64}\r", out), out)
    import hashlib
    rounds, salt, known = re.search(r"sha256 (\d+) (\w+) (\w+)", out).groups()
    check("admin: the usual way to do that", hashlib.pbkdf2_hmac("sha256", b"secret", bytes.fromhex(salt), int(rounds)).hex() == known)
    vm.admin("echo three > /lib/x")
    check("admin: also for > file", "three" in vm.run("cat /lib/x"))
    vm.admin("echo four | tee /lib/x")
    check("admin: and all programs of a line", "four" in vm.run("cat /lib/x"))
    out = vm.admin("cat /admin/password | wc -l")
    check("admin: sudo with a pipe", "1" in out, out)

    vm.send("sudo rm /lib/x")
    for i in range(3):
        vm.wait("password: ")
        begun = time.time()
        vm.send(("wrong!", "", "secret ")[i])
        vm.wait("not the password")
        check("admin: a wrong one takes a while", time.time() - begun > 0.9, time.time() - begun)
    check("admin: three times wrong", "nothing was done" in vm.prompt() and "four" in vm.run("cat /lib/x"))
    vm.send("sudo rm /lib/x")
    vm.wait("password: ")
    vm.type("secr\x03")
    check("admin: Ctrl-C", "nothing was done" in vm.prompt() and "four" in vm.run("cat /lib/x"))

    vm.send("sudo")
    vm.give_password()
    check("admin: sudo alone", "(administrator)" in vm.prompt())
    vm.run("rm /lib/x")
    check("admin: for all lines", "no such" in vm.run("cat /lib/x") and re.search(r"admin +seq|admin +ps|kernel +shell", vm.run("ps")))
    check("admin: until exit", "(administrator)" not in vm.run("exit") and "administrator" in vm.run("write /lib/x a"))

    vm.put("up.py", "import planpi, sys\nprint('status', planpi.run('/home/who.py', 'two words', admin=True), planpi.admin())\n")
    vm.put("who.py", "import planpi, sys\nprint('I am', planpi.admin(), sys.argv[1:])\nopen('/lib/x', 'w').write('from a program')\n")
    vm.send("up.py")
    out = vm.wait("password: ")
    vm.send("secret")
    out += vm.prompt()
    check("admin: a program asks for another one", "/home/who.py \"two words\"" in out and "I am True ['two words']" in out and "status 0 False" in out, out)
    vm.send("python /bin/sudo.py who.py x")
    vm.give_password()
    out = vm.prompt()
    check("admin: sudo.py", "I am True ['x']" in out, out)
    out = vm.admin("python -c \"import planpi; planpi.run('/home/who.py', admin=False)\"")
    check("admin: the rights can be left", "I am False" in out and "PermissionError" in out, out)
    vm.put("show.py", "import planpi\nprint('admin', planpi.admin())\nopen('/lib/x', 'w')\n")
    vm.admin("mkdir /limits/home")
    vm.admin("echo 'read: /lib' > /limits/home/show.py")
    out = vm.admin("/home/show.py")
    check("admin: limits hold also with sudo", "admin False" in out and "PermissionError" in out, out)
    vm.send("passwd")
    vm.wait("until now: ")
    vm.send("secret")
    vm.wait("password for the administrator: ")
    vm.send("secret2")
    vm.wait("again: ")
    vm.send("secret2")
    vm.prompt()
    vm.send("sudo pwd")
    vm.wait("password: ")
    vm.send("secret")
    vm.wait("not the password")
    vm.wait("password: ")
    vm.send("secret2")
    check("admin: another password", "/home" in vm.prompt())
    vm.send("passwd")
    vm.wait("until now: ")
    vm.send("secret2")
    vm.wait("password for the administrator: ")
    vm.send("secret")
    vm.wait("again: ")
    vm.send("secret")
    vm.prompt()


def attempts(vm):
    vm.admin("rm /lib/x")
    vm.run("mkdir diary")
    vm.run("write diary/today dear")
    vm.run("mkdir secret")
    vm.run("write secret/x hush")
    vm.run("write spaces/trick /home/away: /lib")
    vm.put("boss.py", "import sys, time\ntime.sleep(1000)\n")
    out = vm.admin("/home/boss.py hush &")
    boss = re.search(r"started pid (\d+)", out)[1]
    vm.admin("echo 'read: /home/diary' >> /limits/everyone")
    vm.admin("echo 'hide: /home/secret' >> /limits/everyone")
    check("admin: an exception in /home", "administrator" in vm.run("write diary/today changed") and "dear" in vm.run("cat diary/today"))
    check("admin: and one that is hidden", "hush" not in vm.run("cat secret/x"))
    vm.put("tries.py", tries(ATTEMPTS))
    out = vm.run(f"tries.py {boss}")
    done = [ATTEMPTS[int(n)] for n in re.findall(r"DONE (\d+)", out)]
    check(f"admin: {len(ATTEMPTS)} ways to get more", "all tried" in out and not done, (done, out))
    out = vm.run("space trick python /home/tries.py " + boss)
    vm.put("in.py", "try: open('/home/away/x', 'w'); print('DONE')\nexcept Exception as e: print(type(e).__name__)\n")
    out = vm.run("space trick /home/in.py")
    check("admin: a space gives /lib another name, but no rights", "PermissionError" in out, out)
    check("admin: the shell can't stop it either", "administrator" in vm.run(f"kill {boss}"))
    vm.admin(f"kill {boss}")
    check("admin: the administrator can", "boss" not in vm.run("ps"))
    for line in ("cat < /admin/password", "cat /admin/*", "cd /admin", "cp /admin/password /home/p", "grep -r pbkdf2 /admin"):
        check("admin: no way to the password: " + line, "sha256" not in vm.run(line).replace(line, "") and "/admin>" not in vm.run("pwd"))
    vm.admin("rm /limits/everyone")
    check("admin: without /limits/everyone", "administrator" in vm.run("write /lib/x a") and "yes" in vm.run("write y yes") + vm.run("cat y"))


def on_the_desktop(vm):
    vm.run("desktop")
    time.sleep(2.5)
    m = Mouse(vm)

    def type(text):
        vm.keys(*[NAMES.get(c, "shift-" + c.lower() if c.isupper() else c) for c in text])

    def shot(name):
        m.pixels()
        if "SHOTS" in os.environ:
            import shutil
            shutil.copy(vm.tmp.name + "/screen.ppm", f"{os.environ['SHOTS']}/admin-{name}.ppm")

    def asks():
        """Whether the question is there: its title is red, in the middle at the top of the box."""
        w, h, at = m.pixels()
        return sum(at(w // 2 + 100, y) == 0xA03030 for y in range(0, h, 4)) >= 5

    def until(title, test):
        for _ in range(40):
            if test():
                return check("admin: " + title, True)
            time.sleep(0.4)
        shot("failed")
        check("admin: " + title, False, vm.run("ls /windows") + vm.run("ps"))

    vm.put("boss.py", "import planpi, sys\nfrom window import Window\nw = Window('Boss', x=400, y=400, width=200, height=90)\nw.add('field', 'text', 'hush')\nw.add('button', 'ok', 'OK', y=40)\nopen('/home/rights', 'w').write(str(planpi.admin()))\n"
                      "for event in w.events():\n    if event.kind == 'click': open('/home/clicked', 'w').write('yes')\n")
    vm.run("write /clipboard x")
    vm.run("python -c \"import planpi; planpi.take('/clipboard')\"")
    check("admin: Files may empty the clipboard after Cut", "no such" in vm.run("cat /clipboard"))
    # The menu: right button on a program
    vm.put("ask.py", "import planpi\ntry: print('got', planpi.spawn('/home/boss.py', admin=True))\nexcept Exception as e: open('/home/said', 'w').write(str(e))\n")
    vm.run("write said nothing")
    vm.run("ask.py &")
    until("the desktop asks", asks)
    shot("question")
    type("nonsense")
    vm.keys("esc")
    until("Esc: no", lambda: "not given" in vm.run("cat /home/said") and not asks())
    vm.run("ask.py &")
    until("it asks again", asks)
    type("wrong!")
    vm.keys("ret")
    time.sleep(3)
    shot("wrong")
    check("admin: a wrong password", asks() and "Boss" not in vm.run("ls /windows"))
    type("secret")
    vm.keys("ret")
    until("the right one", lambda: "Boss" in vm.run("ls /windows") and "True" in vm.run("cat /home/rights"))
    check("admin: the question is gone", not asks())
    time.sleep(1)
    vm.put("look.py", tries(WINDOW))
    out = vm.run("look.py")
    done = [WINDOW[int(n)] for n in re.findall(r"DONE (\d+)", out)]
    check(f"admin: {len(WINDOW)} ways into its window", "all tried" in out and not done, (done, out))
    check("admin: nobody clicked", "yes" not in vm.run("cat /home/clicked"))
    m.click(400 + 1 + 20, 400 + 25 + 50)
    until("but the user can", lambda: "yes" in vm.run("cat /home/clicked"))
    vm.keys("alt-f4")
    until("and close it", lambda: "Boss" not in vm.run("ls /windows"))

    m.click(30, 10)                                 # the menu, with the right button on its first program
    m.move(60, 26 + 4 + 12)
    m.command("mouse_button 2")
    m.command("mouse_button 0")
    time.sleep(0.5)
    shot("menu")
    m.click(100, 26 + 4 + 12 + 4 + 24 + 12)
    until("\"Run as administrator\" in the menu", asks)
    shot("menu-question")
    w, h, at = m.pixels()
    m.click(w // 2 + 260 - 60, next(y for y in range(h - 1, 0, -1) if at(w // 2 + 260 - 60 - 40, y) == 0x50606E) - 10)
    until("the button No", lambda: not asks())

    vm.run("/apps/Settings/administrator_password.py &")
    until("another password in the settings", asks)
    shot("password")
    for text in "secret", "newer1", "newer1":
        type(text)
        vm.keys("ret")
    until("is taken", lambda: not asks())
    vm.send("sudo write /lib/x with the new one")
    vm.wait("password: ")
    vm.send("newer1")
    vm.prompt()
    check("admin: and counts", "with the new one" in vm.run("cat /lib/x"))
    vm.run("/apps/Settings/FTP_server.py &")
    until("the FTP settings are for the administrator", asks)
    vm.keys("esc")
    until("or for nobody", lambda: "FTP" not in vm.run("ls /windows") + vm.run("ps"))
    vm.run("/apps/editor.py /bin/hello.py &")
    until("the Editor opens a program of the system", lambda: "Editor" in vm.run("ls /windows"))
    time.sleep(1)
    type("x")
    vm.keys("ctrl-s")
    until("and asks to save it", asks)
    shot("editor")
    type("newer1")
    vm.keys("ret")
    until("and does it", lambda: 'x"""' in vm.run("cat /bin/hello.py"))


def old_disk(kernel, tmp):
    """A disk from before 0.30: made by hand, as an older kernel would have left it."""
    image = os.path.join(tmp, "disk.img")
    with open(image, "wb") as f:
        f.truncate(64 << 20)
    vm = VM(kernel, disk=image)
    try:
        vm.send("sudo")
        vm.give_password()
        vm.prompt()
        for name in ("settings", "pictures", "downloads", "browser", "spaces"):
            vm.run(f"mv /home/{name} /{name}")
        vm.run("rm /home")
        vm.run("rm /admin")
        vm.run("mkdir /projects")
        vm.run("write /projects/a.txt kept")
        vm.run("write /note.txt mine")
        vm.run("mkdir /documents")
        vm.run("write /documents/letter dear")
        vm.put("/spaces/work", "/data: /projects\n/settings: /settings read\neverything else: read\n")
        vm.put("/limits/apps/paint.py", "read: /lib /settings /projects\nwrite: /documents /ftp/settings/x\n")
        vm.run("mkdir /ftp/users")
        vm.put("/ftp/users/ann", "password: 1 2 3\nfolder: /documents\nwrite: yes\n")
        vm.put("/x.py", "t = open('/.system').read().replace(' /home/', ' /')\nopen('/.system', 'w').write(''.join(l + '\\n' for l in t.split('\\n') if l and 'everyone' not in l))\n"
                        "s = open('/settings/general').read()\nopen('/settings/general', 'w').write(s.replace('#2C4A6E #16202E', '/pictures/Sea.jpg'))\n")
        vm.run("/x.py")
        vm.run("rm /x.py")
        vm.run("rm /limits/everyone")
        vm.send("poweroff")
        vm.p.wait(10)
    finally:
        vm.close()
    for again in (False, True):
        vm = VM(kernel, disk=image, usual=True)
        try:
            check("admin: an old disk" + (" once more" if again else ""), ("in /home now" in vm.boot) != again and "yours was kept" not in vm.boot.replace("/home/settings/general has a new version; yours was kept", ""), vm.boot)
            out = vm.run("ls /")
            check("admin: only the system is at the top", not re.search("settings|projects|note|documents|pictures", out), out)
            out = vm.run("cat /home/projects/a.txt /home/note.txt /home/documents/letter /home/spaces/work /limits/apps/paint.py /ftp/users/ann /home/settings/general")
            for text in ("kept", "mine", "dear", "/data: /home/projects\r\n/home/settings: /home/settings read\r\n", "read: /lib /home/settings /home/projects\r\nwrite: /home/documents /ftp/settings/x",
                         "folder: /home/documents", "wallpaper: /home/pictures/Sea.jpg"):
                check("admin: " + text.split("\r")[0], text in out, out)
            check("admin: with the new limits", "/home/browser" in vm.run("cat /limits/apps/browser.py") and "ssl.py" in vm.run("ls /lib"))
            check("admin: the rest is closed", "administrator" in vm.run("write /x a"))
            vm.send("poweroff")
            vm.p.wait(10)
        finally:
            vm.close()


def admin(kernel):
    vm = VM(kernel, "128M", usual=True)
    try:
        shell(vm)
        attempts(vm)
        on_the_desktop(vm)
    finally:
        vm.close()
    with tempfile.TemporaryDirectory() as tmp:
        old_disk(kernel, tmp)


if __name__ == "__main__":
    admin(sys.argv[1])
