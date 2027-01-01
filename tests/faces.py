"""faces with a mail server on this computer, and catclock."""
import base64, os, re, shutil, socket, ssl, sys, tempfile, threading, time

from smoke import VM, check
from desktop import Mouse
from network import certificates

PASSWORD = 'se"cret {5}\\ ñ'
GREEK = "Μαρία"


class Mail:
    """As much of IMAP as is needed, with some oddities. Notes what it is told."""

    def __init__(self, folder, name="good"):
        self.told, self.unread, self.odd = [], {}, False
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(f"{folder}/{name}.pem", f"{folder}/{name}.key")
        self.context.set_alpn_protocols(["http/1.1"])    # to see whether that is offered: real mail servers refuse it
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self.accept, daemon=True).start()

    def accept(self):
        while True:
            s, _ = self.listener.accept()
            threading.Thread(target=self.serve, args=(s,), daemon=True).start()

    def serve(self, s):
        try:
            s = self.context.wrap_socket(s, server_side=True)
            if s.selected_alpn_protocol():
                return s.close()
            f = s.makefile("rwb")
            f.write(b"* OK [CAPABILITY IMAP4rev1] ready\r\n")
            f.flush()
            while line := f.readline():
                whole = [line.rstrip(b"\r\n")]
                while m := re.search(rb"\{(\d+)\}$", whole[-1]):
                    f.write(b"+ go on\r\n")
                    f.flush()
                    whole += [f.read(int(m[1])), f.readline().rstrip(b"\r\n")]
                self.told.append(b"|".join(whole))
                self.answer(f, whole)
                f.flush()
        except OSError:
            pass

    def answer(self, f, whole):
        tag, what = whole[0].split(b" ")[:2]
        if what == b"LOGIN":
            if whole[1] != b"ann@example.com" or whole[3].decode() != PASSWORD:
                f.write(tag + b" NO [AUTHENTICATIONFAILED] Invalid credentials\r\n")
                return
        elif what == b"EXAMINE":
            f.write(b"* 5 EXISTS\r\n* OK [UIDVALIDITY 77] fine\r\n")
        elif self.odd:
            f.write(b"* 1 FETCH (UID 1 BODY[] {99999999}\r\n")
            return
        elif b" SEARCH " in whole[0]:
            f.write(b"* SEARCH " + b" ".join(b"%d" % n for n in self.unread) + b"\r\n")
        elif b" FETCH " in whole[0]:
            for n in whole[0].split(b" ")[3].split(b","):
                text = self.unread[int(n)]
                f.write(b"* %s FETCH (UID %s BODY[HEADER.FIELDS (FROM SUBJECT DATE)] {%d}\r\n%s)\r\n" % (n, n, len(text), text))
        f.write(tag + b" OK done\r\n")


def message(sender, subject, date="Sat, 26 Dec 2026 14:05:10 +0200"):
    text = f"From: {sender}\r\nSubject: {subject}\r\nDate: {date}\r\n\r\n"
    return text if isinstance(text, bytes) else text.encode()


def faces(kernel):
    folder = tempfile.TemporaryDirectory()
    certificates(folder.name)
    vm = VM(kernel, "128M")
    try:
        use(vm, folder.name)
        cat(vm)
    except BaseException:
        if "SHOTS" in os.environ:
            Mouse(vm).pixels()
            shutil.copy(vm.tmp.name + "/screen.ppm", os.environ["SHOTS"] + "/faces.ppm")
        raise
    finally:
        vm.close()
        folder.cleanup()


def out(vm, command):
    return vm.run(command).replace("\r", "").split("\n", 1)[1].rsplit("planpi:", 1)[0]


def until(vm, what, command, pattern, times=40):
    for _ in range(times):
        text = out(vm, command)
        if re.search(pattern, text, re.S):
            break
        time.sleep(0.3)
    check("faces: " + what, re.search(pattern, text, re.S), text)


def use(vm, folder):
    mail, false = Mail(folder), Mail(folder, "other")
    word = lambda text, kind="B": f"=?utf-8?B?{base64.b64encode(text.encode()).decode()}?="
    mail.unread = {3: message('"Example, Ann \\"A\\"" <ann@Example.com>', "Lunch?"),
                   10: message(f"{word(GREEK)} <maria@example.gr>", f"{word('Καλη')}\r\n {word('μέρα')} =?iso-8859-7?Q?=E1=E2_x?="),
                   12: message("bare@example.org (Bare Name)", "")}
    vm.put("/ca.pem", open(f"{folder}/ca.pem").read())
    vm.run("cat /ca.pem >> /lib/certificates.pem")
    vm.put("/limits/bin/facesd.py", "read: /lib /home/faces/state\nwrite: /home/faces/mail /home/faces/state\nnetwork: yes\n")
    vm.run("desktop")
    time.sleep(2)
    m = Mouse(vm)
    vm.run("/apps/faces.py &")
    until(vm, "asks for the account", "ls /windows", "faces- your mail/|faces: your mail/")
    setup = re.search(r"(faces. your mail)/", out(vm, "ls /windows"))[1]

    def fill(**fields):
        for name, text in fields.items():
            vm.put("/fill.py", f"import window\nwindow.change({f'/windows/{setup}/{name}'!r}, {text!r})\nimport planpi\nplanpi.append({f'/windows/{setup}/events'!r}, 'change {name}\\n')\n")
            vm.run("python /fill.py")

    def connect():
        vm.run(f"write '/windows/{setup}/events' click ok")

    fill(address="ann@gmail.com")
    until(vm, "advice for Google", f"cat '/windows/{setup}/advice/contents'", "app password")
    fill(address="ann@outlook.com")
    until(vm, "advice for Microsoft", f"cat '/windows/{setup}/advice/contents'", "won't work")
    fill(address="ann")
    connect()
    until(vm, "an address that is none", f"cat '/windows/{setup}/result/contents'", "looks like")
    fill(address="ann@example.com", password=PASSWORD, server=f"10.0.2.2:{false.port}")
    connect()
    until(vm, "a server that isn't who it says", f"cat '/windows/{setup}/result/contents'", "can't prove", 90)
    check("faces: doesn't get the password", not false.told, false.told)
    fill(password="wrong", server=f"10.0.2.2:{mail.port}")
    connect()
    until(vm, "a wrong password", f"cat '/windows/{setup}/result/contents'", "doesn't take.*Invalid credentials", 90)
    time.sleep(2)
    check("faces: is tried once", sum(b" LOGIN" in t for t in mail.told) == 1, mail.told)
    fill(password=PASSWORD)
    connect()
    until(vm, "connected", "ls /windows", "^(?!.*your mail)", 90)
    check("faces: nothing changes on the server", not any(w in t for t in mail.told for w in (b"SELECT", b"STORE", b" BODY[")), mail.told)
    until(vm, "a file for each message", "ls /home/faces/mail", r" 10\n.* 12\n.* 3\n")
    text = out(vm, "cat /home/faces/mail/3")
    check("faces: name, address, subject, time", text == 'from: Example, Ann "A"\naddress: ann@Example.com\nsubject: Lunch?\ntime: 26 Dec 14:05\n', text)
    text = out(vm, "cat /home/faces/mail/10").encode("latin-1").decode()
    check("faces: other alphabets", f"from: {GREEK}\n" in text and "subject: Καλημέρααβ x\n" in text, text)
    text = out(vm, "cat /home/faces/mail/12")
    check("faces: an address with its name behind it", "from: Bare Name\naddress: bare@example.org\nsubject: \n" in text, text)
    text = out(vm, "cat /home/faces/account")
    check("faces: the password isn't kept unasked", "user: ann@example.com" in text and "password" not in text and not re.search('cret.*5', out(vm, "grep -r 'c[r]et' /home/faces /proc")), text)
    until(vm, "how many there are", "cat /windows/faces/contents /windows/faces/status/contents", r"title: faces \(3\).*3 new. Looked at")
    until(vm, "a face for each", "cat /windows/faces/faces/contents", "(sans-bold #FFFFFF .*){3}")

    # faces of one's own
    vm.run("mkdir /home/faces/people")
    vm.run("cp /home/pictures/Sea.jpg /home/faces/people/ann@example.com.jpg")
    until(vm, "a picture is a face", "cat /windows/faces/faces/contents", r"picture \d+ \d+ 64 64 1.ppm")
    vm.run("cp /home/pictures/Night.jpg /home/faces/people/example.gr.jpg")
    until(vm, "one for all of a domain", "cat /windows/faces/faces/contents", r"(picture \d+ \d+ 64 64 \d.ppm.*){2}")
    if "SHOTS" in os.environ:
        m.pixels()
        shutil.copy(vm.tmp.name + "/screen.ppm", os.environ["SHOTS"] + "/faces1.ppm")

    # choosing, removing, and what comes later
    text = out(vm, "cat /windows/faces/faces/contents")
    x, y = map(int, re.findall(r"picture (\d+) (\d+)", text)[0])
    vm.run(f"write /windows/faces/events press {x + 5} {y + 5} faces")
    until(vm, "a click tells more", "cat /windows/faces/who/contents /windows/faces/what/contents", "<maria@example.gr>|<ann@Example.com>")
    chosen = "10" if "maria" in out(vm, "cat /windows/faces/who/contents") else "3"
    vm.run("write /windows/faces/events click picture")
    until(vm, "Picture...", "ls /windows", "The face of")
    window = re.search(r"(The face of [^/]*)/", out(vm, "ls /windows"))[1]
    until(vm, "has pictures to choose from", f"ls '/windows/{window}'", "picture 1/")
    time.sleep(1)
    vm.run(f"write '/windows/{window}/events' press 5 5 picture 1/use")
    until(vm, "which is kept", "ls /home/faces/people", "maria@example.gr.jpg" if chosen == "10" else "ann@example.com.jpg")
    size = os.path.getsize(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../root/home/pictures/Mountains.jpg"))
    check("faces: the one that was chosen", re.search(rf" {size}  (maria|ann)@", out(vm, "ls /home/faces/people")), out(vm, "ls /home/faces/people"))
    vm.run("write /windows/faces/events click remove")
    until(vm, "Remove", "ls /home/faces/mail", rf"^(?!.* {chosen}\n)")
    vm.run("write /home/faces/mail/hello from: Another program")
    until(vm, "another program's file is a face, too", "cat /windows/faces/faces/contents", "Another prog")
    del mail.unread[12]
    mail.unread[13] = message("\"\u202eevil\x07\" <new@example.com>", "x" * 5000)
    until(vm, "a new message comes, and one that was read goes", "ls /home/faces/mail", r"^(?!.* 12\n).* 13\n", 150)
    text = out(vm, "cat /home/faces/mail/13")
    check("faces: nothing that isn't text", "from: evil\n" in text and "x" * 200 + "\n" in text and "x" * 201 not in text, text)
    check("faces: what was removed stays away", f" {chosen}\n" not in out(vm, "ls /home/faces/mail"))
    mail.odd = True
    until(vm, "a server that sends too much", "cat /home/faces/state/status", "waiting.*too much", 150)
    mail.odd = False

    # the end
    pid = re.search(r"(\d+) +\w+ +[\d.]+ +user +facesd.py", vm.run("ps"))
    check("faces: the part with the network is limited", pid)
    owner = re.search(r"pid: (\d+)", out(vm, "cat /windows/faces/contents"))[1]
    check("faces: /proc knows who started it", out(vm, f"cat /proc/{pid[1]}/parent") == owner + "\n")
    vm.run(f"kill {owner}")
    until(vm, "the other part ends with it", "ps", "^(?!.*facesd)")
    vm.run("write /limits/x y")
    vm.run("/apps/faces.py &")
    until(vm, "the next time, only the password is missing", "ls /windows", "your mail/")
    text = out(vm, f"cat '/windows/{setup}/contents' '/windows/{setup}/address/contents'")
    check("faces: the address is there", "focus: password" in text and "ann@example.com" in text, text)
    vm.run(f"write '/windows/{setup}/events' close")
    until(vm, "it works without mail", "cat /windows/faces/status/contents", "Setup connects")
    vm.run("write /windows/faces/events close")
    until(vm, "closed", "ps", "^(?!.*faces)")


def cat(vm):
    m = Mouse(vm)
    vm.run("/apps/catclock.py &")
    until(vm, "catclock: the hands", "ls /windows/catclock/hands", "new.ppm")
    m.move(700, 300)
    x, y = map(int, re.search(r"x: (\d+)\ny: (\d+)", out(vm, "python -c \"import window; window.change('/windows/catclock', x=30, y=40); print(open('/windows/catclock/contents').read())\"")).groups())
    seen = set()
    for _ in range(12):
        look = m.pixels()[2]
        seen.add(tuple(look(x + 1 + i, y + 24 + 370) == 0x202020 for i in range(0, 200, 4)))
        time.sleep(0.13)
    check("catclock: the tail moves", len(seen) > 2, len(seen))
    check("catclock: the cat is there", look(x + 101, y + 24 + 45) == 0x202020 and look(x + 11, y + 24 + 10) == 0xFFFFEA, hex(look(x + 101, y + 69)))
    vm.run("write /windows/catclock/events close")
    until(vm, "catclock: closed", "ps", "^(?!.*catclock)")
    xclock(vm, m)


def xclock(vm, m):
    draw = "import sys; sys.path.insert(0, '/apps'); import xclock; d = xclock.draw(200, 200, %s); p = lambda x, y: sum(d[-120000:][(y * 200 + x) * 3:][:3]) < 500; print('HANDS', [p(*a) for a in ((100, 50), (150, 100), (100, 150), (50, 100), (130, 100), (100, 130), (100, 22))])"
    for when, right in ("3, 0", [1, 0, 0, 0, 1, 0, 0]), ("18, 0", [1, 0, 0, 0, 0, 1, 0]), ("6, 15", [0, 1, 0, 0, 1, 0, 0]), ("6, 15, 0", [1, 1, 0, 0, 1, 0, 1]):
        text = out(vm, 'python -c "' + draw % when + '"')
        check("xclock: the hands at " + when, f"HANDS {[bool(n) for n in right]}" in text, text)
    contents = "cat /windows/xclock/face/contents"
    vm.run("/apps/xclock.py &")
    until(vm, "xclock: a picture", contents, "kind: picture")
    look = "python -c \"import binascii; d = open('/windows/xclock/face/picture.ppm', 'rb').read(); print(d[:12], binascii.crc32(d))\""
    a = out(vm, look)
    check("xclock: of the window's size", "164 164" in a, a)
    vm.run("python -c \"import window; window.change('/windows/xclock', x=300, y=40, width=300, height=200)\"")
    until(vm, "xclock: another size", look, "300 200")
    time.sleep(0.5)
    dots = m.pixels()[2]
    check("xclock: it is seen", any(dots(x, 40 + 24 + 6 + 3) == 0 for x in range(440, 462)) and dots(310, 80) == 0xFFFFFF, [hex(dots(x, 73)) for x in range(440, 462)])
    vm.run("echo menu 1 face >> /windows/xclock/events")
    until(vm, "xclock: seconds", contents, "Without seconds")
    seen = set()
    for _ in range(12):
        seen.add(out(vm, look))
        time.sleep(0.3)
    check("xclock: they go on", len(seen) >= 3, seen)
    vm.run("echo menu 0 face >> /windows/xclock/events")
    until(vm, "xclock: digital", contents, r"text \d+ \d+ 170 sans #000000 \w{3} \d\d \w{3} 20\d\d  \d\d:\d\d:\d\d")
    vm.run("echo close >> /windows/xclock/events")
    until(vm, "xclock: closed", "ps", "^(?!.*xclock)")
    vm.run("/apps/xclock.py -update 60 &")
    until(vm, "xclock: as it was, but without seconds", contents, r"20\d\d  \d\d:\d\d\s*$")
    vm.run("python -c \"import window; window.change('/windows/xclock', x=20, y=40)\"")
    time.sleep(1)
    if "SHOTS" in os.environ:
        vm.run("/apps/xclock.py -analog -update 1 &")
        time.sleep(3)
        m.pixels()
        shutil.copy(vm.tmp.name + "/screen.ppm", os.environ["SHOTS"] + "/xclock.ppm")
        print(vm.run("ps"))
    check("xclock: says what it can do", "usage" in vm.run("/apps/xclock.py -x"))


if __name__ == "__main__":
    faces(sys.argv[1])
