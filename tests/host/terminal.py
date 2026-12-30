"""The terminal and the cryptography of ssh, in the memory-checked build: what must come out, and then nonsense.
Usage: terminal.py [ROUNDS]"""
import os
import random
import sys

import _ssh
import _vt
import sshlib

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 3000


def shows(name, data, rows, columns=20, lines=6, **what):
    s = _vt.Screen(columns, lines, 50)
    s.feed(data)
    text = s.page(s.past)[0].split("\n")
    while text and not text[-1]:
        text.pop()
    got = {k: getattr(s, k) for k in what if k != "answer"}
    if "answer" in what:
        got["answer"] = s.answer()
    if text != rows or got != what:
        sys.exit(f"FAIL  {name}: {text} {got}")
    print("ok   ", name)


shows("lines and tabs", b"a\tb\r\nc\nd\x08e", ["a       b", "c", " e"], x=2, y=2)
shows("a long line goes on", b"x" * 25, ["x" * 20, "x" * 5])
shows("the last column waits", b"x" * 20 + b"\r\ny", ["x" * 20, "y"])
shows("not without wrapping", b"\x1b[?7l" + b"x" * 25 + b"y", ["x" * 19 + "y"])
shows("moving", b"\x1b[3;5Ha\x1b[Ab\x1b[2Dc\x1b[1Gd\x1b[4dz\x1b[H!", ["!", "d   cb", "    a", " z"])
shows("erasing", b"abcdef\x1b[3D\x1b[K\r\n123456\x1b[3D\x1b[1K\r\nqqq\x1b[2K", ["abc", "    56"])
shows("letters in and out", b"abcdef\x1b[1;3H\x1b[2@X\x1b[1;1H\x1b[P\x1b[5X", ["     ef"])
shows("rows in and out", b"1\r\n2\r\n3\r\n4\x1b[2;1H\x1b[L\x1b[1;1H\x1b[M", ["", "2", "3", "4"])
shows("a part that scrolls", b"1\r\n2\r\n3\r\n4\r\n5\x1b[2;4r\x1b[4;1H\nx\x1b[2;1H\x1bMy", ["1", "y", "3", "4", "5"])
shows("what goes up is kept", b"".join(b"%d\r\n" % i for i in range(10)), ["5", "6", "7", "8", "9"], past=5)
shows("the other page", b"main\x1b[?1049h\x1b[Hvim", ["vim"], other=True)
shows("and back", b"main\x1b[?1049h\x1b[Hvim\x1b[?1049l!", ["main!"], other=False)
shows("lines", b"\x1b(0lqk\x1b(Blqk", ["┌─┐lqk"])
shows("UTF-8, and what isn't", b"\xce\xb1\xe4\xb8\xadx\xff\xc3(\xed\xa0\x80", ["α中 x��(�"])
shows("a wide letter doesn't fit", b"x" * 19 + b"\xe4\xb8\xad", ["x" * 19, "中"])
shows("titles and other texts", b"\x1b]0;hello \xce\xb1\x07a\x1b]8;;http://x\x1b\\b\x1bP+q\x1b\\c", ["abc"], title="hello α")
shows("answers", b"\x1b[3;4H\x1b[6n\x1b[c\x1b[5n", [], answer=b"\x1b[3;4R\x1b[?62;22c\x1b[0n")
shows("modes", b"\x1b[?1h\x1b[?2004h\x1b[?25l", [], app_cursor=True, brackets=True, visible=False)
shows("as at the start", b"\x1b[?1h\x1b[?25l\x1b[31mx\x1bcy", ["y"], app_cursor=False, visible=True)
s = _vt.Screen(10, 2)
s.feed(b"\x1b[31ma\x1b[38;5;196mb\x1b[38;2;1;2;3mc\x1b[0;7md\x1b[0;1;4me\x1b[0;48:2::4:5:6mf")
if s.page(0)[1:] != ("0 0 1 #d0433b, 0 1 2 #ff0000, 0 2 3 #010203, 0 3 4 #101418", "0 3 4 #d8dce2, 0 5 6 #040506", "0 4 5 bold+underline"):
    sys.exit(f"FAIL  colors: {s.page(0)}")
print("ok    colors")

random.seed(ROUNDS)
PIECES = [b"\x1b[", b"\x1b", b"\x1b]0;", b"\x07", b"\x1b\\", b"\x1b(0", b"\x1b[?1049h", b"\x1b[?1049l", b"\x1b[?6h", b"\x1b[4h", b"\x1b[3J", b"\xe4\xb8\xad" * 5, b"\xce\xb1", b"\n" * 5, b"\x1bM", b"\t",
          b"text " * 9, b"\x1b7", b"\x1b8", b"\x1b[38;5;", b"\x1b[48:2:", b"\x1b#8", b"\x1b[!p", b"\x0e", b"\x0f"]
for i in range(ROUNDS):
    s = _vt.Screen(random.randrange(0, 50), random.randrange(0, 20), random.choice((0, 1, 5, 100)))
    for _ in range(random.randrange(1, 60)):
        kind = random.randrange(8)
        if kind < 3:
            data = random.choice(PIECES)
        elif kind < 6:
            data = b"\x1b[" + random.choice((b"", b"", b"?", b">", b"!")) + random.choice((b";", b":")).join(str(random.choice((0, 1, 2, 3, 7, 18, 47, 200, 99999999))).encode() for _ in range(random.randrange(0, 20 if random.random() < .1 else 4))) + bytes([random.randrange(0x40, 0x7F)])
        elif kind == 6:
            data = os.urandom(random.randrange(30))
        else:
            data = b"w" * random.randrange(120)
        s.feed(data)
        if random.random() < 0.05:
            s.resize(random.randrange(0, 60), random.randrange(0, 25))
        if not (0 <= s.x < s.columns and 0 <= s.y < s.rows):
            sys.exit("FAIL  the cursor is outside")
    n = random.randrange(-3, s.past + s.rows + 3)
    s.page(n)
    s.page(n, n + 1, random.randrange(-2, 60), n + 3, random.randrange(-2, 60), 0xFF)
    s.row(n), s.text(n - 2, random.randrange(-2, 60), n + 9, random.randrange(-2, 60)), s.answer(), s.title
print("ok   ", ROUNDS, "terminals with nonsense")

keys = [sshlib.make_key("", "c")[0], sshlib.make_key("secret", "c", rounds=1)[0]]
if not sshlib.KeyFile(keys[1]).open("secret") or sshlib.KeyFile(keys[1]).open("Secret"):
    sys.exit("FAIL  a key with a passphrase")
from binascii import a2b_base64, b2a_base64
for i in range(ROUNDS):
    data = bytearray(a2b_base64("".join(random.choice(keys).split("\n")[1:-2])))
    for _ in range(random.randrange(1, 5)):
        data[random.randrange(len(data))] = random.choice((0, 1, 255, random.randrange(256)))
    if random.random() < 0.2:
        data = data[:random.randrange(len(data))]
    try:
        key = sshlib.KeyFile(sshlib.BEGIN + "\n" + b2a_base64(bytes(data)).decode() + sshlib.END)
        if key.kdf == "none" or key.rounds < 5:
            key.secret or key.open("secret")
    except sshlib.SSHError:
        pass
    kind = random.choice(("ed25519", "rsa256", "rsa512", "p256", "p384", "p521"))
    if _ssh.verify(kind, os.urandom(random.choice((0, 32, 65, 97, 133, 270))), os.urandom(random.randrange(100)), os.urandom(random.choice((0, 64, 96, 132, 256)))):
        sys.exit("FAIL  a signature by chance")
    blob = sshlib.string("ssh-" + random.choice(("rsa", "ed25519"))) + os.urandom(random.randrange(80))
    try:
        sshlib.check_signature(blob, b"x", sshlib.string("ssh-ed25519") + sshlib.string(os.urandom(64)), "ssh-ed25519")
    except sshlib.SSHError:
        pass
print("ok   ", ROUNDS, "damaged keys and signatures")
