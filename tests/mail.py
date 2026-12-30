"""Mail with a mail server on this computer: IMAP and SMTP."""
import base64, email, email.policy, http.server, os, struct, zlib, re, shutil, socket, ssl, sys, tempfile, threading, time
from email.message import EmailMessage

from smoke import VM, check
from desktop import Mouse
from faces import PASSWORD, out
from network import certificates

FOLDERS = {"INBOX": "", "Sent": "\\Sent", "Trash": "\\Trash", "&A5EDwQPHA7UDrwO,-": ""}


def png(width, height, color):
    piece = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + piece(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + piece(b"IDAT", zlib.compress((b"\0" + bytes(color) * width) * height)) + piece(b"IEND", b"")


def structure(m):
    s = lambda x: "NIL" if x is None else '"' + str(x).replace("\\", "\\\\").replace('"', '\\"') + '"'
    if m.is_multipart():
        return "(" + "".join(map(structure, m.get_payload())) + f' "{m.get_content_subtype()}" ("boundary" "x") NIL NIL)'
    names = [("charset", m.get_content_charset())] if m.get_content_charset() else []
    data = m.get_payload()
    place = m.get_content_disposition()
    file = m.get_filename()
    where = f'({s(place)} ({s("filename")} {s(email.header.Header(file, "utf-8").encode() if not file.isascii() else file)}))' if file else f"({s(place)} NIL)" if place else "NIL"
    lines = f" {data.count(chr(10))}" if m.get_content_maintype() == "text" else ""
    return (f'({s(m.get_content_maintype())} {s(m.get_content_subtype())} ' + ("(" + " ".join(f"{s(k)} {s(v)}" for k, v in names) + ")" if names else "NIL")
            + f' {s(m.get("Content-ID"))} NIL {s(m.get("Content-Transfer-Encoding", "7BIT").upper())} {len(data)}{lines} NIL {where} NIL)')


def piece(m, number):
    for n in number.split("."):
        if m.is_multipart():
            m = m.get_payload()[int(n) - 1]
    return m.get_payload().encode("ascii", "surrogateescape").replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


class Server:
    """As much of both protocols as is needed. boxes: {folder: {uid: [bytes, flags]}}; sent: what came by SMTP."""

    def __init__(self, folder, name="good"):
        self.told, self.sent, self.boxes, self.next, self.odd, self.refuse, self.hang_up, self.most, self.full = [], [], {f: {} for f in FOLDERS}, 100, None, None, False, 35 << 20, False
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(f"{folder}/{name}.pem", f"{folder}/{name}.key")
        self.imap, self.smtp, self.start = (self.listen(f) for f in (self.serve_imap, self.serve_smtp, self.serve_start))

    def listen(self, what):
        listener = socket.create_server(("127.0.0.1", 0))

        def one(s):
            try:
                what(s)
            except (OSError, ValueError):
                pass
            finally:
                s.close()

        def all():
            while True:
                s, _ = listener.accept()
                threading.Thread(target=one, args=(s,), daemon=True).start()
        threading.Thread(target=all, daemon=True).start()
        return listener.getsockname()[1]

    def put(self, folder, data, flags=()):
        self.next += 1
        self.boxes[folder][self.next] = [data, set(flags)]
        return self.next

    # ---- IMAP ----
    def serve_imap(self, s):
        f = self.context.wrap_socket(s, server_side=True).makefile("rwb")
        f.write(b"* OK ready\r\n")
        f.flush()
        self.at = None
        while line := f.readline():
            whole = [line.rstrip(b"\r\n")]
            while m := re.search(rb"\{(\d+)\}$", whole[-1]):
                f.write(b"+ go on\r\n")
                f.flush()
                whole += [f.read(int(m[1])), f.readline().rstrip(b"\r\n")]
            self.told.append(b"|".join(whole))
            tag, what = whole[0].split(b" ")[:2]
            wrong = self.answer(f, whole, what, whole[0].decode())
            f.write(tag + (b" NO " + wrong if wrong else b" OK done") + b"\r\n")
            f.flush()

    def answer(self, f, whole, what, line):
        if what == b"LOGIN":
            if whole[1] != b"ann@example.com" or whole[3].decode() != PASSWORD:
                return b"[AUTHENTICATIONFAILED] Invalid credentials"
        elif what == b"CAPABILITY":
            f.write(b"* CAPABILITY IMAP4rev1 MOVE UIDPLUS\r\n")
        elif what == b"LIST":
            for name, role in FOLDERS.items():
                f.write(f'* LIST (\\HasNoChildren {role}) "/" "{name}"\r\n'.encode())
            f.write(b'* LIST (\\Noselect) "/" "Nothing"\r\n* LIST () "/" {13}\r\n../../etc/bad\r\n')
        elif what == b"SELECT":
            name = whole[1].decode()
            if name not in self.boxes:
                return b"no such folder"
            self.at = self.boxes[name]
            f.write(b"* %d EXISTS\r\n* OK [UIDVALIDITY 77] fine\r\n" % len(self.at))
        elif what == b"CREATE":
            self.boxes[whole[1].decode()] = {}
        elif what == b"APPEND":
            if self.full:
                return b"[OVERQUOTA] No more room"
            self.put(whole[1].decode(), whole[3], re.findall(r"\\\w+", whole[2].decode()))
        elif " FETCH " in line:
            if self.odd:
                f.write(self.odd)
                return
            by_uid, which, items = re.match(r"\S+ (UID )?FETCH (\S+) \((.*)\)$", line).groups()
            keys, chosen = sorted(self.at), set()
            for r in which.split(","):
                a, _, b = r.partition(":")
                chosen |= {k for i, k in enumerate(keys, 1) if int(a) <= (k if by_uid else i) <= int(b or a)}
            for uid in sorted(chosen):
                data, flags = self.at[uid]
                m, got = email.message_from_bytes(data), [f"UID {uid}".encode()]
                if "FLAGS" in items:
                    got.append(f"FLAGS ({' '.join(sorted(flags))})".encode())
                if "INTERNALDATE" in items:
                    got.append(b'INTERNALDATE "26-Dec-2026 14:05:10 +0100"')
                if "BODYSTRUCTURE" in items:
                    got.append(b"BODYSTRUCTURE " + structure(m).encode())
                if head := re.search(r"BODY\.PEEK\[(HEADER\.FIELDS \((.*?)\))\]", items):
                    text = b"".join(k.encode() + b": " + str(v).encode("utf-8", "surrogateescape") + b"\r\n" for k, v in m.items() if k.upper() in head[2].split()) + b"\r\n"
                    got.append(b"BODY[%s] {%d}\r\n%s" % (head[1].encode(), len(text), text))
                if part := re.search(r"BODY\.PEEK\[([\d.]+)\]<(\d+)\.(\d+)>", items):
                    text = piece(m, part[1])[int(part[2]):][:int(part[3])]
                    got.append(b"BODY[%s]<%s> {%d}\r\n%s" % (part[1].encode(), part[2].encode(), len(text), text))
                f.write(b"* %d FETCH (%s)\r\n" % (keys.index(uid) + 1, b" ".join(got)))
        elif " STORE " in line:
            uid, sign, flag = re.search(r"STORE (\d+) ([+-])FLAGS\.SILENT \((.*)\)", line).groups()
            (self.at[int(uid)][1].add if sign == "+" else self.at[int(uid)][1].discard)(flag)
        elif " MOVE " in line:
            self.put(whole[1].decode(), *self.at.pop(int(re.search(r"MOVE (\d+)", line)[1])))
        elif " EXPUNGE " in line:
            uid = int(line.split()[-1])
            if "\\Deleted" in self.at[uid][1]:
                del self.at[uid]

    # ---- SMTP ----
    def serve_smtp(self, s):
        self.speak(self.context.wrap_socket(s, server_side=True), True)

    def serve_start(self, s):
        self.speak(s, False)

    def speak(self, s, safe, greet=True):
        f = s.makefile("rwb")

        def say(text):
            f.write(text.encode() + b"\r\n")
            f.flush()
        if greet:
            say("220-hello\r\n220 there")
        to = []
        while line := f.readline().decode().strip():
            self.told.append(line.encode())
            word = line.split(" ")[0].upper()
            if word == "EHLO":
                say(f"250-me\r\n250-SIZE {self.most}\r\n250 AUTH PLAIN LOGIN" if safe else "250-me\r\n250-AUTH PLAIN\r\n250 STARTTLS")
            elif word == "STARTTLS":
                say("220 go")
                return self.speak(self.context.wrap_socket(s, server_side=True), True, False)
            elif word == "AUTH":
                ok = safe and base64.b64decode(line.split()[2]) == b"\0ann@example.com\0" + PASSWORD.encode()
                say("235 fine" if ok else "535 5.7.8 Wrong password")
            elif word == "RCPT":
                if self.refuse and self.refuse in line:
                    say("550 5.1.1 No such user here")
                    continue
                to.append(re.search("<(.*)>", line)[1])
                say("250 ok")
            elif word == "DATA":
                say("354 go on")
                data = b""
                while (line := f.readline()) != b".\r\n":
                    data += line[1:] if line[:1] == b"." else line
                self.sent.append((to, data))
                if self.hang_up:                # it has it, but nobody hears that
                    return
                say("250 taken")
            else:
                say("250 ok")


def letter(sender, subject, text, to="ann@example.com", html=None, files=(), inside=(), **more):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"] = sender, to, subject, more.pop("date", "Sat, 26 Dec 2026 14:05:10 +0200")
    m["Message-ID"] = f"<{abs(hash(subject))}@x.org>"
    for k, v in more.items():
        m[k.replace("_", "-")] = v
    m.set_content(text, cte="base64" if not text.isascii() else None)
    if html:
        m.add_alternative(html, subtype="html")
        for ident, data in inside:
            m.get_payload()[1].add_related(data, "image", "png", cid=f"<{ident}>")
    for name, data in files:
        m.add_attachment(data, maintype="application", subtype="octet-stream", filename=name)
    return m.as_bytes()


def mail(kernel):
    folder = tempfile.TemporaryDirectory()
    certificates(folder.name)
    vm = VM(kernel, "128M")
    try:
        use(vm, Server(folder.name), Server(folder.name, "other"), folder.name)
    except BaseException:
        shot(vm, "mail-failed")
        raise
    finally:
        vm.close()
        folder.cleanup()


def shot(vm, name):
    if "SHOTS" in os.environ:
        Mouse(vm).pixels()
        shutil.copy(vm.tmp.name + "/screen.ppm", f"{os.environ['SHOTS']}/{name}.ppm")


def use(vm, server, false, folder):
    def until(what, command, pattern, seconds=30):
        end = time.time() + seconds
        while True:
            text = out(vm, command).encode("latin-1", "replace").decode("utf-8", "replace") if isinstance(command, str) else str(command())
            if re.search(pattern, text, re.S):
                return check("mail: " + what, True) or text
            if time.time() > end:
                check("mail: " + what, False, text[-3000:] + out(vm, "cat /home/mail/state/status /home/mail/state/output") + vm.run("ps")[-900:] + str(server.told[-6:]))
            time.sleep(0.4)

    def events(window, *lines):
        vm.put("/ev.py", f"import planpi\nplanpi.append({f'/windows/{window}/events'!r}, {chr(10).join(lines) + chr(10)!r})\n")
        vm.run("python /ev.py")

    def fill(window, **fields):
        vm.put("/fill.py", "import window\n" + "".join(f"window.change({f'/windows/{window}/{n}'!r}, {t!r})\n" for n, t in fields.items()))
        vm.run("python /fill.py")

    asked, told = [], []

    class Web(http.server.BaseHTTPRequestHandler):          # nobody may ever come here
        def do_GET(self):
            asked.append(self.path)
            told.append(str(self.headers))
            data = {"/photo.png": png(200, 100, (200, 0, 0)), "/back.png": png(300, 300, (0, 200, 0)), "/big.png?a=1&b=2": b"\x89PNG\r\n\x1a\nbroken"}.get(self.path)
            self.send_response(200 if data else 404)
            self.send_header("Set-Cookie", "who=ann")
            self.send_header("Content-Length", str(len(data or b"")))
            self.end_headers()
            self.wfile.write(data or b"")
        def log_message(self, *a):
            pass
    site = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Web)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    there = f"http://10.0.2.2:{site.server_port}"
    page = f"""<html><head><title>T</title><meta http-equiv="refresh" content="0;url={there}/refresh"><link rel="stylesheet" href="{there}/style.css">
        <style>@import url({there}/import.css); h1{{color:#aa0011}} body{{background:#ffeedd url({there}/back.png)}} .gone{{display:none}}</style><script src="{there}/a.js"></script></head>
        <body onload="document.title='ran'"><h1>Big sale</h1><p class="gone">unseen words</p><p>Καλημέρα <b>Άννα</b></p>
        <script>document.write("SCRIPTRAN");new Image().src="{there}/script.png"</script>
        <img src="{there}/pixel.png?ann" width=1 height=1><img src="{there}/photo.png" alt="a photo" width=200 height=100><img src="data:image/png;base64,iVBORw0KGgo=" alt="inside">
        <img src="cid:logo%40x" alt="the logo" width=50 height=40><img src="{there}/big.png?a=1&amp;b=2" alt="broken one"><img src="http://192.168.77.1/router" alt="r">
        <svg width=40 height=40><image href="{there}/svg.png" width=40 height=40 /></svg><iframe src="{there}/frame"></iframe><video src="{there}/film" autoplay></video>
        <object data="{there}/object"></object><form action="{there}/form"><input name=password><button>Sign in</button></form>
        <p><a href="https://evil.example.net/login?u=ann">www.mybank.example</a></p><p><a href="{there}/ordinary">Read more</a></p><p><a href="javascript:alert(1)">Run this</a></p>
        <p><a href="mailto:help@example.org?subject=x">Write to us</a></p><p>The end</p></body></html>"""
    p = server.put("INBOX", letter("news@example.net", "Sale", "Only the text of the sale\n", html=page, inside=[("logo@x", png(50, 40, (0, 0, 200)))], date="Sat, 26 Dec 2026 11:00:00 +0200"), ["\\Seen"])
    deep = server.put("INBOX", letter("deep@example.net", "Deep", "Text of the deep one\n", html="<table><tr><td>" * 5000 + "x" + "<b><i>" * 9000, date="Sat, 26 Dec 2026 10:00:00 +0200"), ["\\Seen"])

    big = bytes(range(256)) * 1500
    server.put("Sent", letter("ann@example.com", "Old", "x", to="z@example.org", date="Fri, 25 Dec 2026 10:00:00 +0530"))
    a = server.put("INBOX", letter('"Example, Bob" <bob@example.org>', "Lunch?", "Hello Ann,\n\nat one?\n> no\n", to="ann@example.com, Carl <carl@example.org>", Cc="dora@example.org", References="<r1@x>", date="Sat, 26 Dec 2026 12:00:00 +0200"))
    g = server.put("INBOX", letter("Μαρία <maria@example.gr>", "Καλημέρα κόσμε", "Γεια σου Άννα\n", files=[("../../../etc/λίστα.bin", big), ("two.txt", b"second")], date="Sat, 26 Dec 2026 13:00:00 +0200"))
    h = server.put("INBOX", letter("shop@example.net", "Offer", "", html="x") .replace(b"", b"", 0) if False else
                   b"From: shop@example.net\r\nTo: ann@example.com\r\nSubject: Offer\r\nDate: Sat, 26 Dec 2026 14:00:00 +0200\r\nMIME-Version: 1.0\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<style>p{}</style><p>Cheap <a href='https://example.net/x'>things</a><script>evil()</script></p>\r\n", ["\\Seen"])
    bad = server.put("INBOX", b"From: a<b\x1b[2J\r\nReply-To: x\r\nSubject: =?utf-8?B?!!!?= \xff\xfe\tseen: yes\r\nTo: <\r\nDate: 99 Foo 1\r\n\r\nstrange \x1b[31m text\x07\r\n")
    server.put("&A5EDwQPHA7UDrwO,-", letter("old@example.org", "Archived", "from the archive\n"))

    vm.put("/ca.pem", open(f"{folder}/ca.pem").read())
    vm.run("cat /ca.pem >> /lib/certificates.pem")
    vm.run("write /private do not show")
    vm.put("/limits/bin/maild.py", "read: /lib /home/mail/boxes /home/mail/outbox /home/mail/state\nwrite: /home/mail/boxes /home/mail/outbox /home/mail/state\nnetwork: yes\n")
    vm.run("desktop")
    time.sleep(2)
    vm.run("/apps/mail.py &")
    until("asks for the account", "ls /windows", "Mail- your account|Mail: your account")
    account = re.search(r"(Mail. your account)", out(vm, "ls /windows"))[1]
    result = f"cat '/windows/{account}/result/contents'"
    fill(account, name="Ann Δ", address="ann@example.com", password=PASSWORD, imap=f"10.0.2.2:{false.imap}", smtp=f"10.0.2.2:{server.smtp}")
    events(account, "click ok")
    until("a server that isn't who it says", result, "can't prove", 60)
    check("mail: doesn't get the password", not false.told, false.told)
    fill(account, password="wrong", imap=f"10.0.2.2:{server.imap}")
    events(account, "click ok")
    until("a wrong password", result, "Invalid credentials", 60)
    time.sleep(2)
    check("mail: is tried once", sum(b" LOGIN" in t for t in server.told) == 1, server.told)
    fill(account, password=PASSWORD)
    events(account, "click ok")
    until("connected", "ls /windows", r"^(?!.*your account).*Mail", 60)
    check("mail: the password isn't kept unasked", "password" not in out(vm, "cat /home/mail/account") and "imap: 10.0.2.2" in out(vm, "cat /home/mail/account"), out(vm, "cat /home/mail/account"))

    # ---- reading ----
    text = until("the folders", "cat /windows/Mail/folders/contents", "Inbox.*Sent.*Trash.*Αρχείο")
    check("mail: a folder with a bad name is only a name", "etc-bad" in text and ".." not in text, text)
    text = until("the messages", "cat /windows/Mail/messages/contents", r"\n  shop@example.net\tOffer\t2026-12-26 14:00\n\* Μαρία\tΚαλημέρα κόσμε\t2026-12-26 13:00\n\* Example, Bob\tLunch\?\t2026-12-26 12:00")
    until("how many are new", "cat /windows/Mail/contents", r"title: Mail \(3\)")
    until("every message is a folder", f"ls /home/mail/boxes/INBOX/{a}", "body.*info")
    text = until("texts come by themselves", f"cat /home/mail/boxes/INBOX/{g}/info /home/mail/boxes/INBOX/{g}/body", "Γεια σου Άννα")
    check("mail: names of attachments can't lead elsewhere", re.search(r"file 1: 2 base64 \d+ [^/\n.]*etc-λίστα.bin\nfile 2: 3 base64 \d+ two.txt\n", text), text)
    until("grep finds mail", "grep -r 'at one' /home/mail/boxes", f"INBOX/{a}/body")
    text = until("a page as text", f"cat /home/mail/boxes/INBOX/{h}/body", "Cheap things <https://example.net/x>")
    check("mail: without its scripts", "evil" not in text and "{" not in text, text)
    text = until("a strange message", f"cat /home/mail/boxes/INBOX/{bad}/info /home/mail/boxes/INBOX/{bad}/body", "strange")
    check("mail: can't pretend anything", "seen: no\n" in text and "\nseen: yes" not in text and "\x1b" not in text and "\x07" not in text, text)
    check("mail: nothing is marked as read by that", not any(b"STORE" in t for t in server.told) and not any("\\Seen" in server.boxes["INBOX"][n][1] for n in (a, g)))

    def select(uid):
        rows = out(vm, "cat /windows/Mail/messages/contents").encode("latin-1").decode().partition("\n\n")[2].split("\n")
        want = {a: "Lunch?", g: "Καλημέρα κ", h: "Offer", p: "Sale", deep: "Deep"}[uid]
        n = next(i for i, r in enumerate(rows) if want in r)
        events("Mail", f"select {n} messages")
    select(g)
    until("one that is opened", "cat /windows/Mail/text/contents", "Γεια σου Άννα")
    until("is read, for the server too", lambda: server.boxes["INBOX"][g][1], "Seen")
    until("and here", "cat /windows/Mail/contents", r"title: Mail \(2\)")
    until("its attachments", "cat /windows/Mail/files/contents", "drop: .*λίστα.bin.two.txt")
    shot(vm, "mail")
    vm.run("write /home/downloads/two.txt mine")
    for i in 0, 1:
        events("Mail", f"menu {i} files")
        until("asks where", "ls /windows", "Save attachment/")
        time.sleep(0.8)
        events("Save attachment", "click ok")
        until("and goes on", "ls /windows", "^(?!.*Save attachment)")
    until("are saved", "ls /home/downloads", "two 2.txt")
    vm.put("/same.py", "import os\nf = [n for n in os.listdir('/home/downloads') if n.endswith('.bin')][0]\nwith open('/home/downloads/' + f, 'rb') as x: print('same', x.read() == bytes(range(256)) * 1500)\n")
    until("whole", "python /same.py", "same True")
    check("mail: and nothing is replaced", "mine" in out(vm, "cat /home/downloads/two.txt") and "second" in out(vm, "cat '/home/downloads/two 2.txt'"))

    events("Mail", "menu 1 files")
    until("asks again", "ls /windows", "Save attachment/")
    time.sleep(0.8)
    vm.run("python -c \"import window; window.change('/windows/Save attachment/path', '/home/two.txt')\"")
    events("Save attachment", "click ok")
    until("anywhere in /home", "cat /home/two.txt", "second")
    until("and says so", "cat /windows/Mail/status/contents", "Saved: /home/two.txt")
    check("mail: nothing is left", "saved" not in out(vm, "ls /home/mail/state/saved").replace("/saved", ""), out(vm, "ls /home/mail/state/saved"))

    # ---- pages ----
    def dialogs():
        return re.findall(r"(Mail \d+)/", out(vm, "ls /windows"))
    select(p)
    text = until("a page", "cat /windows/Mail/page/contents", "Big sale.*Read.*The end")
    shot(vm, "mail-page")
    check("mail: it has its colors", "#aa0011" in text and "background: #ffeedd" in text, text[:600])
    check("mail: in Greek, too", "Καλημέρα" in text and "Άννα" in text, text)
    check("mail: nothing of its scripts, and what it hides", "SCRIPTRAN" not in text and "unseen" not in text and "document" not in text, text)
    check("mail: no pictures, but what they would show", "\npicture " not in text and "a photo" in text, text)
    check("mail: the text is a file still", "Only the text" in out(vm, f"cat /home/mail/boxes/INBOX/{p}/body"))
    hands = {m[5]: (int(m[1]) + int(m[3]) // 2, int(m[2]) + int(m[4]) // 2) for m in re.finditer(r"(?m)^hand (\d+) (\d+) (\d+) (\d+) (.*)$", text)}

    def click(where):
        x, y = next(v for k, v in hands.items() if where in k)
        events("Mail", f"press {x} {y} page")
    click("evil")
    text = until("a link says where it leads", "cat '/windows/Mail 2/a text/contents'", "evil.example.net")
    check("mail: and that it pretends", "CAREFUL: it says www.mybank.example" in text, text)
    shot(vm, "mail-link")
    events("Mail 2", "click Cancel")
    until("it isn't opened", "ls /windows", "^(?!.*Mail 2)")
    click("ordinary")
    text = until("another link", "cat '/windows/Mail 2/a text/contents'", "10.0.2.2")
    check("mail: that doesn't pretend", "CAREFUL" not in text, text)
    events("Mail 2", "click Cancel")
    until("that is closed", "ls /windows", "^(?!.*Mail 2)")
    click("javascript")
    until("a script behind a link", "cat /windows/Mail/status/contents", "leads nowhere")
    check("mail: opens nothing", not dialogs() and "browser.py" not in vm.run("ps"))
    click("mailto")
    until("a mail address begins a message", "cat '/windows/New message/to/contents'", "help@example.org")
    events("New message", "click cancel")
    until("that isn't written", "ls /windows", "^(?!.*New message)")
    vm.run("python -c \"import window; window.change('/windows/Mail', width=700)\"")
    events("Mail", "resize 700 560")
    until("for another width it is made anew", "cat /windows/Mail/page/contents", "top: 0 2.*The end")
    events("Mail", "click view")
    until("the same as text", "cat /windows/Mail/text/contents", "Only the text")
    until("which stays so", "cat /home/settings/mail", "show: text")
    events("Mail", "click view")
    until("and as a page again", "cat /windows/Mail/page/contents", "The end")
    select(deep)
    until("a page that is meant to break it", "cat /windows/Mail/head/contents", "deep@")
    time.sleep(18)
    print("      it is shown as", "a page" if "page" in re.split(r"[\s/]+", out(vm, "ls /windows/Mail")) else "text")
    check("mail: doesn't", "mailpage" not in vm.run("ps") and "mail.py" in vm.run("ps"), vm.run("ps"))
    select(h)
    until("a message that is only a page", "cat /windows/Mail/page/contents", "Cheap.*things")
    check("mail: nobody was asked for anything", not asked, asked)

    # ---- their pictures, if the user wants them ----
    until("no pictures to show", "ls /windows/Mail", "^(?!.*pictures)")
    vm.put("/limits/bin/mailget.py", "read: /lib /home/mail/pictures\nwrite: /home/mail/pictures\nnetwork: yes\n")
    select(p)
    until("pictures are offered", "cat /windows/Mail/pictures/contents", "Show pictures")
    check("mail: nobody was asked by that", not asked, asked)
    shot(vm, "mail-offer")
    events("Mail", "click pictures")
    text = until("they are shown", "cat /windows/Mail/page/contents", r"\npicture .*The end", 60)
    until("the button goes", "ls /windows/Mail", "^(?!.*pictures)")
    shot(vm, "mail-pictures")
    check("mail: only pictures were got, and none that nobody can see", sorted(asked) == ["/back.png", "/big.png?a=1&b=2", "/photo.png"], asked)
    check("mail: without telling who asks", not any(w in t.lower() for t in told for w in ("cookie", "referer", "accept-language", "planpi")), told)
    there_now = out(vm, "ls /windows/Mail/page")
    check("mail: from the net and from inside of the message", "200x100" in there_now and "50x40" in there_now and "300x300" in there_now, there_now)
    check("mail: a broken one is its description", "broken one" in text and "a photo" not in text and "the logo" not in text, text)
    Mouse(vm).pixels()
    data = open(vm.tmp.name + "/screen.ppm", "rb").read()
    check("mail: with their colors on the screen", data.count(bytes((200, 0, 0)) * 100) >= 90, data.count(bytes((200, 0, 0)) * 100))
    events("Mail", "resize 700 560", "click view")
    until("as text again", "cat /windows/Mail/text/contents", "Only the text")
    events("Mail", "click view")
    until("and with pictures again", "cat /windows/Mail/page/contents", r"\npicture .*The end")
    check("mail: which aren't got again", len(asked) == 3, asked)
    select(h)
    until("another message", "cat /windows/Mail/page/contents", "Cheap.*things")
    check("mail: nothing of them is left there", ".ppm" not in out(vm, "ls /windows/Mail/page"))
    select(p)
    until("they are offered anew", "cat /windows/Mail/pictures/contents", "Show pictures")
    check("mail: and not shown", "\npicture " not in out(vm, "cat /windows/Mail/page/contents") and len(asked) == 3, asked)
    select(h)
    vm.run("cp /limits/bin/mailget.py /limits/bin/probe2.py")
    vm.put("/bin/probe2.py", "import os\nfor p in '/home/mail/boxes', '/home/mail/account', '/home/mail/state', '/home':\n    try:\n        os.listdir(p) if p != '/home/mail/account' else open(p).close()\n        print('YES', p)\n    except OSError:\n        print('no', p)\n")
    text = vm.run("/bin/probe2.py")
    check("mail: what gets them can read no mail", text.count("no /home") == 4 and "YES" not in text, text)
    vm.run("cp /limits/bin/mailpage.py /limits/bin/probe.py")
    vm.put("/bin/probe.py", f"""import os, socket
def may(name, what):
    try:
        what()
        print(name, "YES")
    except OSError:
        print(name, "no")
may("read-mail", lambda: open("/home/mail/boxes/INBOX/{p}/page").close())
may("read-account", lambda: open("/home/mail/account").close())
may("read-home", lambda: os.listdir("/home"))
may("write-mail", lambda: open("/home/mail/boxes/INBOX/{p}/page", "w").close())
may("write-home", lambda: open("/home/x", "w").close())
may("window", lambda: os.mkdir("/windows/x"))
may("network", lambda: socket.create_connection(("10.0.2.2", {site.server_port}), 5))
may("internet", lambda: socket.create_connection(("1.1.1.1", 53), 5))
""")
    text = vm.run("/bin/probe.py")
    check("mail: what draws pages may read mail", "read-mail YES" in text, text)
    check("mail: and nothing else", text.count(" YES") == 1 and text.count(" no") == 7, text)

    # ---- answering ----
    select(a)
    until("another message", "cat /windows/Mail/text/contents", "at one")
    events("Mail", "click all")
    until("an answer", "ls /windows", "Re- Lunch|Re: Lunch")
    window = re.search(r"(Re. Lunch\?)", out(vm, "ls /windows"))[1]
    text = until("to all but oneself", f"cat '/windows/{window}/to/contents' '/windows/{window}/cc/contents' '/windows/{window}/text/contents'", "> at one")
    check("mail: with their names and the text", '"Example, Bob" <bob@example.org>' in text and "Carl <carl@example.org>, dora@example.org" in text and "ann@" not in text and ">> no" in text, text)
    events(window, *[f"key {ord(c)}" for c in "Ναι!"], "key 10", "key 46")
    until("typing", f"cat '/windows/{window}/text/contents'", r"Ναι!\n\.\n")
    server.refuse = "dora"
    events(window, "click send")
    until("an address that isn't taken", "ls /windows", "Mail 2|Mail/.*Mail")
    until("the reason", "grep -r 'No such user' /windows", "dora")
    check("mail: then nobody gets it", not server.sent, server.sent)
    vm.run("rm '/windows/Mail 2'")
    server.refuse = None
    events(window, "click send")
    until("sent", lambda: len(server.sent), "^1$")
    until("and its window closes", "ls /windows", "^(?!.*Lunch)")
    to, data = server.sent[0]
    m = email.message_from_bytes(data, policy=email.policy.default)
    check("mail: to everybody", to == ["bob@example.org", "carl@example.org", "dora@example.org"], to)
    check("mail: from whom, about what", (m["from"], m["subject"]) == ("Ann Δ <ann@example.com>", "Re: Lunch?"), (m["from"], m["subject"]))
    original = email.message_from_bytes(server.boxes["INBOX"][a][0])
    check("mail: it belongs to the first one", m["in-reply-to"] == original["message-id"] and m["references"] == "<r1@x> " + original["message-id"], m.items())
    check("mail: the text, with a line that is only a dot", m.get_content().replace("\r", "").startswith("Ναι!\n.\n"), m.get_content())
    check("mail: the time zone of an earlier one", m["date"].endswith("+0530"), m["date"])
    until("a copy is in Sent", lambda: len(server.boxes["Sent"]), "^2$")
    until("the first one is marked", "cat /windows/Mail/messages/contents", "> Example, Bob")

    # ---- by a program; and a connection that breaks at the worst moment ----
    def program_sends(name, subject):
        vm.put("/send.py", f"import os, planpi\nplanpi.replace('/home/mail/outbox/{name}.new', None, 'to: Eve <eve@example.org>\\nsubject: {subject}\\n\\nIt is done.\\n')\n"
               f"os.rename('/home/mail/outbox/{name}.new', '/home/mail/outbox/{name}')\nplanpi.append('/home/mail/state/do', 'send\\n')\n")
        vm.run("python /send.py")
    program_sends("x", "Backup")
    until("a program sends", lambda: [t for t, _ in server.sent[1:]], r"^\[\['eve@example.org'\]\]$")
    until("and nothing is left of it", "ls /home/mail/outbox", r"^\s*$")
    server.hang_up = True
    program_sends("y", "Broken")
    until("nobody knows whether it was sent", "cat /home/mail/outbox/y.wrong", "Maybe it was sent")
    server.hang_up = False
    events("Mail", "menu 99 nothing")
    vm.run("write /home/mail/state/do send")
    time.sleep(3)
    check("mail: so it isn't sent again by itself", len(server.sent) == 3, len(server.sent))
    vm.run("rm /home/mail/outbox/y.wrong")
    vm.run("rm /home/mail/outbox/y.unsent")
    vm.run("write /home/mail/state/do 'save 1 1 ../../private'")
    vm.put("/orders.py", "import planpi\nfor o in ('open', 'open x INBOX', 'delete 99999 INBOX', 'save 9 101 INBOX', 'look ../..', 'dance', 'open 101 ../INBOX'): planpi.append('/home/mail/state/do', o + '\\n')\n")
    vm.run("python /orders.py")
    time.sleep(3)
    check("mail: strange orders do nothing", "maild.py" in vm.run("ps") and len(server.boxes["INBOX"]) == 6, vm.run("ps"))
    for n in re.findall(r"(Mail \d+)/", out(vm, "ls /windows")):       # what it says of them
        vm.run(f"rm '/windows/{n}'")
    time.sleep(1)
    for _ in range(12):
        left = re.findall(r"(Mail \d+)/", out(vm, "ls /windows"))
        if not left:
            break
        vm.run(f"rm '/windows/{left[0]}'")
        time.sleep(0.6)

    # ---- attachments ----
    before = len(server.sent)
    vm.put("/make.py", "with open('/home/λίστα.bin', 'wb') as f: f.write(bytes(range(256)) * 12000)\nwith open('/home/a.txt', 'w') as f: f.write('small\\n')\n")
    vm.run("python /make.py")
    events("Mail", "click new")
    until("a message with attachments", "ls /windows", "New message")

    def attach(path):
        events("New message", "click attach")
        until("the files to choose from", "cat '/windows/Attach a file/files/contents'", "Name.Size")
        fill("Attach a file", path=path)
        events("Attach a file", "click ok")
        until("one is chosen", "ls /windows", "^(?!.*Attach)")
    attach("/home/a.txt")
    attach("/home/λίστα.bin")
    until("they are shown", "cat '/windows/New message/files/contents'", r"a.txt \(6 B\), λίστα.bin \(2.9 MB\)")
    events("New message", "click attach")
    until("a folder", "cat '/windows/Attach a file/files/contents'", r"up\t\.\..*folder\tmail.*file\ta.txt\t6 B")
    shot(vm, "mail-attach")
    rows = out(vm, "cat '/windows/Attach a file/files/contents'").encode("latin-1").decode().partition("\n\n")[2].split("\n")
    events("Attach a file", f"open {next(i for i, r in enumerate(rows) if r.startswith('folder\tmail\t'))} files")
    until("can be opened", "cat '/windows/Attach a file/folder/contents'", "/home/mail")
    fill("Attach a file", path="nothing.txt")
    events("Attach a file", "enter path")
    until("what isn't there is refused", "cat '/windows/Attach a file/wrong/contents'", "no such file")
    events("Attach a file", "click cancel")
    until("and nothing is chosen", "ls /windows", "^(?!.*Attach)")
    attach("/home/a.txt")
    fill("New message", to="eve@example.org", subject="Files")
    server.most = 1 << 20
    events("New message", "key 72", "key 105", "click send")
    until("too much for the server", "cat '/windows/Mail 2/a text/contents'", "takes")
    check("mail: is said before it is sent", len(server.sent) == before, len(server.sent))
    for name in dialogs():
        events(name, "click OK")
    server.most = 35 << 20
    until("the message stays", "cat '/windows/New message/send/contents'", "Send$|Send\\s*$")
    until("nothing is left in the outbox", "ls /home/mail/outbox", r"^\s*$")
    shot(vm, "mail-files")
    events("New message", "click send")
    until("sent with attachments", lambda: len(server.sent) - before, "^1$", 90)
    m = email.message_from_bytes(server.sent[-1][1], policy=email.policy.default)
    files = {f.get_filename(): f.get_payload(decode=True) for f in m.iter_attachments()}
    check("mail: they are whole", files == {"a.txt": b"small\n", "λίστα.bin": bytes(range(256)) * 12000}, {k: len(v) for k, v in files.items()})
    check("mail: with the text", m.get_body().get_content().strip() == "Hi" and not m.defects, m.get_body().get_content())
    until("the copy in Sent has them, too", lambda: max(len(d) for d, _ in server.boxes["Sent"].values()) == len(server.sent[-1][1]), "True", 90)
    until("that window closes", "ls /windows", "^(?!.*New message)")
    until("and the outbox is empty", "ls /home/mail/outbox", r"^\s*$")
    vm.put("/send.py", "import os, planpi\nos.makedirs('/home/mail/outbox/z.files')\nwith open('/home/mail/outbox/z.files/log.txt', 'w') as f: f.write('done')\nwith open('/home/mail/outbox/z.new', 'w') as f: f.write('to: eve@example.org\\nsubject: Log\\n\\nsee there')\n"
           "os.rename('/home/mail/outbox/z.new', '/home/mail/outbox/z')\nplanpi.append('/home/mail/state/do', 'send\\n')\n")
    vm.run("python /send.py")
    until("a program sends a file", lambda: len(server.sent) - before, "^2$")
    m = email.message_from_bytes(server.sent[-1][1], policy=email.policy.default)
    check("mail: that is right", [(f.get_filename(), f.get_content()) for f in m.iter_attachments()] == [("log.txt", "done")], server.sent[-1][1])
    del server.sent[before:]

    # ---- forwarding ----
    parse = lambda data: email.message_from_bytes(data, policy=email.policy.default)
    select(g)
    until("a message to forward", "cat /windows/Mail/head/contents", "Μαρία")
    events("Mail", "click forward")
    text = until("forwarding", "ls /windows", r"(Fwd. Καλημέρα κόσμε)", 60)
    window = re.search(r"(Fwd. Καλημέρα κόσμε)", text)[1]
    text = until("begins with the text", f"cat '/windows/{window}/text/contents'", "Forwarded message.*Γεια σου Άννα")
    check("mail: and says whose it is", "From: Μαρία <maria@example.gr>" in text and "Subject: Καλημέρα κόσμε" in text and "Date: 2026-12-26 13:00" in text, text)
    until("and the attachments", f"cat '/windows/{window}/files/contents'", r"etc-λίστα.bin \(375 KB\), two.txt \(6 B\)")
    shot(vm, "mail-forward")
    fill(window, to="eve@example.org")
    events(window, "click send")
    until("it goes", lambda: len(server.sent) - before, "^1$", 60)
    m = parse(server.sent[-1][1])
    files = {f.get_filename(): f.get_payload(decode=True) for f in m.iter_attachments()}
    check("mail: with all that belongs to it", (m["subject"], len(files)) == ("Fwd: Καλημέρα κόσμε", 2) and sorted(map(len, files.values())) == [6, len(big)] and big in files.values(), (m["subject"], {k: len(v) for k, v in files.items()}))
    check("mail: as a message of its own", m["in-reply-to"] is None and m["references"] is None, m.items())
    until("nothing of it is left here", "ls /home/mail/attached", r"^\s*$")
    select(a)
    until("one without attachments", "cat /windows/Mail/text/contents", "at one")
    events("Mail", "click forward")
    until("is there at once", "ls /windows", "Fwd. Lunch")
    events(re.search(r"(Fwd. Lunch\?)", out(vm, "ls /windows"))[1], "close")
    until("and goes unasked if nothing was changed", "ls /windows", "^(?!.*Fwd)")

    # ---- drafts ----
    drafts = lambda: server.boxes.get("Drafts", {})
    events("Mail", "click all")
    until("an answer to keep", "ls /windows", r"Re. Lunch\?")
    window = re.search(r"(Re. Lunch\?)", out(vm, "ls /windows"))[1]
    events(window, *[f"key {ord(c)}" for c in "Αύριο"])
    until("begun", f"cat '/windows/{window}/text/contents'", "Αύριο")
    events(window, "click attach")
    until("a file for it", "cat '/windows/Attach a file/files/contents'", "Name.Size")
    fill("Attach a file", path="/home/a.txt")
    events("Attach a file", "click ok")
    until("is there", f"cat '/windows/{window}/files/contents'", "a.txt")
    events(window, "close")
    until("closing it asks", "cat '/windows/Mail 2/a text/contents'", "Keep this message as a draft")
    events("Mail 2", "click Go on writing")
    until("and one can go on", "ls /windows", "^(?!.*Mail 2)")
    check("mail: with all of it", "Αύριο" in out(vm, f"cat '/windows/{window}/text/contents'").encode("latin-1").decode())
    fill(window, to="Bob <bob@example.org>, carl at work")
    events(window, "click draft")
    until("what is no address is not lost in silence", f"cat '/windows/{window}/note/contents'", "carl at work is no mail address")
    shot(vm, "mail-note")
    fill(window, to="Bob <bob@example.org>")
    server.full = True
    events(window, "click draft")
    until("no room on the server", "cat '/windows/Mail 2/a text/contents'", "No more room")
    events("Mail 2", "click OK")
    server.full = False
    until("the message is still there", f"cat '/windows/{window}/draft/contents'", "Save draft")
    events(window, "close")
    until("asked again", "ls /windows", "Mail 2")
    events("Mail 2", "click Save draft")
    until("it is kept on the server", lambda: len(drafts()), "^1$")
    until("and the window closes", "ls /windows", "^(?!.*Lunch)")
    first, (data, flags) = next(iter(drafts().items()))
    m = parse(data)
    check("mail: as a draft", flags == {"\\Draft", "\\Seen"} and m["to"] == "Bob <bob@example.org>" and m["subject"] == "Re: Lunch?" and "Αύριο" in m.get_body().get_content(), (flags, data[:900]))
    check("mail: with its file", [f.get_content() for f in m.iter_attachments()] == ["small\n"])
    check("mail: that belongs to the first message", m["in-reply-to"] == original["message-id"], m.items())
    check("mail: nobody got it", len(server.sent) == before + 1)
    text = until("there is a folder for them now", "cat /windows/Mail/folders/contents", "Inbox.*Drafts.*Sent")
    names = text.partition("\n\n")[2].split("\n")

    # one from another program, with somebody who is hidden
    other = server.put("Drafts", b"From: ann@example.com\r\nTo: carl@example.org\r\nBcc: Secret <boss@example.org>\r\nSubject: Half\r\nDate: Sat, 26 Dec 2026 09:00:00 +0200\r\n\r\nfrom my phone\r\n", ["\\Draft", "\\Seen"])
    events("Mail", f"select {names.index('Drafts')} folders")
    text = until("both are there", "cat /windows/Mail/messages/contents", "to Bob.*Half")
    until("they can be edited", "cat /windows/Mail/reply/contents", "Edit")
    rows = text.partition("\n\n")[2].split("\n")
    events("Mail", f"open {next(i for i, r in enumerate(rows) if 'Lunch' in r)} messages")
    text = until("a draft is opened", f"cat '/windows/{window}/text/contents'", "Αύριο.*> at one")
    until("with its attachment", f"cat '/windows/{window}/files/contents'", "a.txt")
    events(window, *[f"key {ord(c)}" for c in "Yes. "])
    until("and changed", f"cat '/windows/{window}/text/contents'", "Yes. Αύριο")
    server.full = True
    events(window, "click draft")
    until("if that can't be saved", "cat '/windows/Mail 2/a text/contents'", "No more room")
    check("mail: the older one stays", first in drafts(), list(drafts()))
    events("Mail 2", "click OK")
    server.full = False
    until("it can be tried again", f"cat '/windows/{window}/draft/contents'", "Save draft")
    events(window, f"key {ord('S') & 31}")
    until("the new one comes instead of the old one", lambda: first not in drafts() and len(drafts()) == 2, "True")
    second = max(drafts())
    m = parse(drafts()[second][0])
    check("mail: with what was changed", "Yes. Αύριο" in m.get_body().get_content() and [f.get_content() for f in m.iter_attachments()] == ["small\n"], drafts()[second][0][:900])
    check("mail: references aren't doubled", m["references"].split() == ["<r1@x>", original["message-id"]], m["references"])
    until("its window closes", "ls /windows", "^(?!.*Lunch)")
    text = until("the list shows it", "cat /windows/Mail/messages/contents", "to Bob.*Half")
    rows = text.partition("\n\n")[2].split("\n")
    events("Mail", f"open {next(i for i, r in enumerate(rows) if 'Lunch' in r)} messages")
    until("it is opened again", f"cat '/windows/{window}/files/contents'", "a.txt")
    events(window, "click send")
    until("and sent", lambda: len(server.sent) - before, "^2$")
    until("then the draft is gone", lambda: list(drafts()) == [other], "True")
    m = parse(server.sent[-1][1])
    check("mail: it is what was written", server.sent[-1][0] == ["bob@example.org", "carl@example.org", "dora@example.org"] and "Yes. Αύριο" in m.get_body().get_content(), server.sent[-1][0])
    until("that window closes, too", "ls /windows", "^(?!.*Lunch)")
    until("one is left", "cat /windows/Mail/messages/contents", r"\n\n[^\n]*Half[^\n]*$")
    events("Mail", "select 0 messages", "click reply")
    until("nobody is hidden from who writes", "cat /windows/Half/bcc/contents", "Secret <boss@example.org>")
    shot(vm, "mail-draft")
    events("Half", "click draft")
    until("it is saved", lambda: other not in drafts() and len(drafts()) == 1, "True")
    check("mail: with them", parse(next(iter(drafts().values()))[0])["bcc"] == "Secret <boss@example.org>")
    until("and closed", "ls /windows", "^(?!.*Half)")
    until("the new one is in the list", "cat /windows/Mail/messages/contents", r"\n\n[^\n]*Half[^\n]*$")
    time.sleep(1)
    events("Mail", "select 0 messages", "click reply")
    until("the last one", "cat /windows/Half/bcc/contents", "Secret")
    events("Half", "click send")
    until("goes to the hidden ones", lambda: len(server.sent) - before, "^3$")
    check("mail: and doesn't tell of them", server.sent[-1][0] == ["carl@example.org", "boss@example.org"] and b"boss" not in server.sent[-1][1] and b"Bcc" not in server.sent[-1][1], server.sent[-1])
    until("no drafts are left", lambda: len(drafts()), "^0$")
    vm.run("write /home/mail/outbox/k.new x")
    vm.put("/send.py", f"import os, planpi\nwith open('/home/mail/outbox/k.new', 'w') as f: f.write('to: eve@example.org\\nsubject: K\\ndraft: yes\\nreplaces: {a} INBOX\\n\\nx')\nos.rename('/home/mail/outbox/k.new', '/home/mail/outbox/k')\nplanpi.append('/home/mail/state/do', 'send\\n')\n")
    vm.run("python /send.py")
    until("a program saves one", lambda: len(drafts()), "^1$")
    time.sleep(1)
    check("mail: which can't replace what is no draft", a in server.boxes["INBOX"])
    del server.sent[before:]
    names = out(vm, "cat /windows/Mail/folders/contents").encode("latin-1").decode().partition("\n\n")[2].split("\n")
    events("Mail", f"select {names.index('Inbox')} folders")
    until("the inbox again", "cat /windows/Mail/messages/contents", "Lunch.*Sale")
    until("where it says Reply", "cat /windows/Mail/reply/contents", "Reply")

    # ---- deleting ----
    select(h)
    until("chosen", "cat /windows/Mail/page/contents", "Cheap")
    events("Mail", "click delete")
    until("deleted", lambda: h in server.boxes["INBOX"], "False")
    check("mail: it is in the trash", any(b"Offer" in d for d, _ in server.boxes["Trash"].values()))
    until("and gone here", "ls /home/mail/boxes/INBOX", rf"^(?!.*{h})")
    names = out(vm, "cat /windows/Mail/folders/contents").encode("latin-1").decode().partition("\n\n")[2].split("\n")
    events("Mail", f"select {names.index('Αρχείο')} folders")
    until("another folder", "cat /windows/Mail/messages/contents", "old@example.org\tArchived")

    # ---- new mail, and a server that says nonsense ----
    events("Mail", f"select {names.index('Inbox')} folders")
    server.put("INBOX", letter("new@example.org", "Fresh", "just now\n"))
    until("new mail comes", "cat /windows/Mail/messages/contents", "Fresh", 60)
    for what, odd in (("too much", b"* 1 FETCH (UID 1 BODY[] {99999999}\r\n"), ("no brackets", b"* 1 FETCH )))((\r\n* 2 FETCH (UID x FLAGS 5)\r\n* 3 FETCH (UID 9999999999999 FLAGS NIL \"\r\n")):
        server.odd = odd
        time.sleep(35)
        server.odd = None
        until("after a server that says " + what, "cat /windows/Mail/messages/contents", "Fresh", 90)
    pid = re.search(r"(\d+) +\w+ +[\d.]+ +user +maild.py", vm.run("ps"))
    check("mail: the part with the network is limited", pid and "limited" in out(vm, f"cat /proc/{pid[1]}/status"))
    check("mail: the password is nowhere", "cret" not in out(vm, "grep -r 'c[r]et' /home/mail /proc"))
    events("Mail", "click new")
    until("a new message", "ls /windows", "New message")
    time.sleep(1)
    shot(vm, "mail-new")
    events("New message", "click cancel")
    until("that is given up", "ls /windows", "^(?!.*New message)")
    events("Mail", "close")
    until("closed, and nothing goes on", "ps", "^(?!.*mail)")

    # ---- the other way to send: encrypted only after the first words ----
    vm.run("/apps/mail.py bob@example.org &")
    until("a message without Mail", "cat '/windows/New message/to/contents'", "bob@example.org")
    fill("New message", subject="Later")
    events("New message", "key 104", "key 105", "click send")
    until("waits for it", "cat '/windows/New message/note/contents'", "when Mail is connected")
    vm.run("/apps/mail.py &")
    until("asks for the password only", f"cat '/windows/{account}/contents'", "focus: password")
    fill(account, password=PASSWORD, smtp=f"10.0.2.2:{server.start}")
    events(account, "click ok")
    until("and goes then, with STARTTLS", lambda: [t for t, _ in server.sent[3:]], "bob@", 60)
    said = [t.split(b" ")[0] for t in server.told]
    last = len(said) - 1 - said[::-1].index(b"STARTTLS")
    check("mail: the password only after that", b"AUTH" in said[last:] and said[last - 1] == b"EHLO", said[last - 3:])
    until("its window closes", "ls /windows", "^(?!.*New message)")
    until("what was read stays read", "cat /windows/Mail/messages/contents", r"  Μαρία")
    events("Mail", "close")
    until("closed again", "ps", "^(?!.*mail)")


if __name__ == "__main__":
    mail(sys.argv[1])
    print("all passed")
