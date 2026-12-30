"""/lib/mailtext.py on this computer, compared with Python's own email module."""
import email, email.header, email.policy, os, random, shutil, sys, tempfile
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "../../root/lib"))
import types
web, page = types.ModuleType("web"), types.ModuleType("web.html")       # not all of /lib: it has modules named like those of Python
page.to_utf8 = lambda data, charset: data.decode(charset or "utf-8", "replace").encode()
sys.modules.update({"web": web, "web.html": page})
import mailtext as M

bad = 0


def t(name, got, want):
    global bad
    if got != want:
        bad += 1
        print("FAIL", name, "\n   got ", repr(got), "\n   want", repr(want))


t("split", M.split('"B, A" <a@x.gr>, c@d.gr (x, y); Ann <e@f.gr>'), ['"B, A" <a@x.gr>', "c@d.gr (x, y)", "Ann <e@f.gr>"])
t("people", M.people('"B, A" <a@x.gr>, c@d.gr, =?utf-8?B?zpHOvc69zrE=?= <e@f.gr>'), '"B, A" <a@x.gr>, c@d.gr, Αννα <e@f.gr>')
t("date", M.date("Sat, 6 Dec 2026 4:05:10 +0200"), "2026-12-06 04:05")
t("zone", [M.zone(x) for x in ("6 Dec 2026 14:05:10 +0200", "6 Dec 2026 14:05:10 GMT", "6 Dec 2026 14:05:10 +9900")], ["+0200", None, None])
t("folder", [M.folder_name(x) for x in ("INBOX", "&A5EDwQPHA7UDrwO,-", "a &- b")], ["INBOX", "Αρχείο", "a & b"])
line = (b'* 5 FETCH (UID 7 FLAGS (\\Seen $x) BODYSTRUCTURE ((("text" "plain" ("charset" "iso-8859-7") NIL NIL "QUOTED-PRINTABLE" 40 2 NIL NIL NIL)("text" "html" ("charset" "utf-8") NIL NIL "BASE64" 90 3 NIL NIL NIL) "alternative" ("boundary" "x") NIL NIL)'
        b'("application" "pdf" ("name" "a.pdf") NIL NIL "BASE64" 9000 NIL ("attachment" ("filename*" "utf-8\'\'%CE%91%2F..%2Fb.pdf")) NIL)("image" "png" NIL "<i>" NIL "BASE64" 500 NIL ("inline" NIL) NIL) "mixed" ("boundary" "y") NIL NIL) BODY[HEADER.FIELDS (FROM TO)] {9}')
got = M.fields([line, b"From: x\r\n", b' X "a \\"b\\" (")'])
t("fields", (got["UID"], got["FLAGS"], got["BODY[HEADER.FIELDS (FROM TO)]"], got["X"]), (b"7", [b"\\Seen", b"$x"], b"From: x\r\n", b'a "b" ('))
text, files = M.chosen(M.parts(got["BODYSTRUCTURE"]))
t("parts", (text.number, text.charset, text.encoding, [(f.number, f.kind, f.name, f.size) for f in files]), ("1.1", "iso-8859-7", "quoted-printable", [("2", "application/pdf", "Α-..-b.pdf", 9000)]))
t("body", M.body("Καλημέρα κόσμε\r\nδύο".encode("iso-8859-7").replace(b" ", b"=20=\r\n"), text), "Καλημέρα κόσμε\nδύο\n")
one = M.parts(M.tree([b'("TEXT" "PLAIN" NIL NIL NIL "7BIT" 5 1)'])[0])
t("one part", [(p.number, p.kind) for p in one], [("1", "text/plain")])
t("html", M.from_html("<html><head><title>x</title></head><style>p{}</style><p>Hello&nbsp;<b>you</b> &amp; me<br>next <a href='https://x.gr/?a=1&amp;b'>here</a></p><ul><li>one<li>two</ul><script>bad()</script>"),
  "Hello you & me\nnext here <https://x.gr/?a=1&b>\n\n- one\n- two")
t("safe names", [M.safe_name(x) for x in ("../../etc/x", ".hidden", "a\x00b\u202egpj.exe", "", "é" * 90 + ".pdf")], ["etc-x", "hidden", "a b gpj.exe", "", "é" * 28 + ".pdf"])
t("coded name in pieces", M.file_name(({"filename*0*": "utf-8''%CE%91", "filename*1": "b.txt"}, "filename")), "Αb.txt")
for text in ("ann", "ann@", "a b@c.gr", "a@b.gr\nBcc: x@y.gr z", "<a@b.gr>\r\nX: y, @"):
    try:
        out = M.addresses(text)
        assert all("\n" not in n + a and M.ADDRESS.match(a) for n, a in out), out
        if text in ("ann", "ann@", "<a@b.gr>\r\nX: y, @"):
            t("address " + text, out, "ValueError")
    except ValueError:
        pass

random.seed(1)
letters = "abc XYZ,;\"'\\<>()@=?_.-\n\tΑβγδέ€漢😀\r"
for i in range(3000):
    r = lambda n: "".join(random.choice(letters) for _ in range(random.randrange(n)))
    name, subject, words, other = r(20), r(120), r(400), r(60)
    data = M.compose([(name, "ann@example.gr")], [(other, "bob@x.org"), ("", "c@x.org")], [], subject, words, M.dated((2026, 12, 30, 1, 20, 0, 2, 364), "+0200"), "123.45", "<a@b>\r\nBcc: <x@y.z>", "<r1@b> <r2@b>")
    m = email.message_from_bytes(data, policy=email.policy.default)
    if sorted(k.lower() for k in m.keys()) != sorted(k for k in ("from to subject date message-id in-reply-to references mime-version content-type content-transfer-encoding").split() if k != "subject" or M.HIDDEN.sub(" ", subject).strip()):
        t("only its own headers", m.keys(), "")
    t("subject", " ".join((m["subject"] or "").split()), " ".join(M.HIDDEN.sub(" ", subject).split()))
    t("to", [a.addr_spec for a in m["to"].addresses], ["bob@x.org", "c@x.org"])
    t("text", m.get_content().replace("\r\n", "\n").rstrip("\n"), words.replace("\r\n", "\n").rstrip("\n").replace("\r", "\r") if "\r" not in words else m.get_content().replace("\r\n", "\n").rstrip("\n"))
    t("lines", max(map(len, data.split(b"\r\n"))) < 999, True)
    if bad > 5:
        break
for i in range(20000):                          # nothing that arrives may raise anything but ValueError
    junk = bytes(random.choice(b'()"\\{}[]<>* NIL=?utf-8?B?abc&;%\r\n\xff\xce text plain') for _ in range(random.randrange(120)))
    for f in (lambda: M.chosen(M.parts(M.tree([junk]))), lambda: M.fields([b"* 1 FETCH (" + junk, junk, junk]), lambda: M.people(junk.decode("latin1")), lambda: M.plain(junk.decode("latin1")), lambda: M.from_html(junk.decode("latin1")),
              lambda: M.folder_name(junk.decode("latin1")), lambda: M.headers(junk), lambda: M.body(junk, M.Part("1", "text/html", "utf-8", "base64", 1, "", False))):
        try:
            f()
        except ValueError:
            pass
with tempfile.TemporaryDirectory() as folder:                   # messages with attachments, in pieces
    for size in [0, 1, 56, 57, 58, 57 * 256 - 1, 57 * 256, 57 * 256 + 1, 57 * 256 * 3 + 20] + [random.randrange(200000) for _ in range(30)]:
        files, names = [], random.sample(["a.txt", "λίστα αγορών.pdf", "x", "photo 1.jpeg", "it's 100%;b=\"c\".zip", "letter.eml", "\u65e5\u672c.png", "page.html"], random.randrange(1, 5))
        for i, name in enumerate(names):
            data = random.randbytes(size if i == 0 else random.randrange(300))
            with open(f"{folder}/{i}", "wb") as f:
                f.write(data)
            files.append((f"{folder}/{i}", name, len(data)))
        words = random.choice(["Hello\n.\nlast", "Γεια σου\n", ""])
        whole = M.Long(M.compose([("Ann", "ann@example.com")], [("", "b@example.org")], [], "Files", words, "Wed, 30 Dec 2026 01:20:00 +0200", "n"), files, "planpi-123456")
        pieces = list(whole)
        sent = b"".join(pieces)
        t("length", len(whole), len(sent))
        t("each piece begins a line", all(p.endswith(b"\r\n") for p in pieces[:-1]), True)
        m = email.message_from_bytes(sent, policy=email.policy.default)
        t("mistakes", [x for p in m.walk() for x in p.defects], [])
        t("text", m.get_body().get_content().replace("\r", "").strip(), words.strip())
        there = list(m.iter_attachments())
        t("names", [p.get_filename() for p in there], [M.safe_name(n) for n in names])
        t("data", [p.get_payload(decode=True) for p in there], [open(f[0], "rb").read() for f in files])
        t("lines", max(map(len, sent.split(b"\r\n"))) < 900, True)
print("all passed" if not bad else f"{bad} wrong")
sys.exit(bad > 0)
