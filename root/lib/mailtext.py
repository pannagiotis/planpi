"""What mail is made of: headers, parts, addresses, the names of folders; and new messages to send.

/bin/maild.py and /bin/facesd.py use it. It gets what strangers have written, so it believes nothing: what doesn't
fit is left out, and what can't be seen on a screen is removed."""
import re
from binascii import a2b_base64, b2a_base64

WORD = re.compile(r"=\?([^?\s]+)\?([bBqQ])\?([^?]*)\?=")
HIDDEN = re.compile("[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]+")    # some would show a text backwards
UNSEEN = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b\u200e\u200f\u202a-\u202e\u2060-\u2069\ufeff]+")      # the same, in a text of several lines
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
DAYS = "Mon Tue Wed Thu Fri Sat Sun".split()
ADDRESS = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$")


# ---- headers ----
def in_utf8(data, charset):
    from web.html import to_utf8
    return bytes(to_utf8(data, charset.split("*")[0])).decode("utf-8", "replace")


def base64(data):
    data = re.sub(rb"[^A-Za-z0-9+/]", b"", data)
    if len(data) % 4 == 1:
        data = data[:-1]
    return a2b_base64(data + b"=" * (-len(data) % 4))


def quoted(data):
    """Quoted-printable: =41 for a byte, and = at the end of a line that goes on."""
    data = re.sub(rb"=[ \t]*\r?\n", b"", data)
    return re.sub(rb"=([0-9A-Fa-f]{2})", lambda h: bytes([int(h.group(1), 16)]), data)


def decode_word(m):
    data = m.group(3).encode()
    try:
        return in_utf8(base64(data) if m.group(2) in "bB" else quoted(data.replace(b"_", b" ")), m.group(1))
    except (ValueError, LookupError):
        return m.group(0)


def plain(text, most=200):
    """What a header says, in one line."""
    text = re.sub(r"\?=\s+=\?", "?==?", text)   # the space between two such words isn't meant
    return HIDDEN.sub(" ", WORD.sub(decode_word, text)).strip()[:most]


def headers(data):
    """{name: text} of the lines of a header."""
    try:
        text = data.decode()
    except UnicodeError:
        text = in_utf8(data, "iso-8859-1")
    out = {}
    for line in re.sub(r"\r?\n[ \t]+", " ", text).split("\n"):
        name, colon, value = line.partition(":")
        if colon and name.lower() not in out:
            out[name.lower()] = value.strip()
    return out


def sender(text):
    """(name, address) of: "Ann Example" <ann@example.com>, or ann@example.com (Ann), or only the address."""
    m = re.match(r'\s*("(?:[^"\\]|\\.)*"|[^<"]*)\s*<([^<>\s]*)>', text)
    if m:
        name = m.group(1).strip()
        if name[:1] == '"':
            name = re.sub(r"\\(.)", r"\1", name[1:-1])
        address = m.group(2)
    else:
        m = re.match(r"\s*([^\s,(]+)\s*(?:\(([^)]*)\))?", text)
        name, address = (m.group(2) or "", m.group(1)) if m else ("", "")
    address = plain(address, 100)
    return plain(name, 100) or address or "nobody", address


def split(text):
    """The addresses in a list, which has commas between them, but maybe also in names."""
    out, start, inside, deep, i = [], 0, False, 0, 0
    while i < len(text):
        c = text[i]
        if c == "\\" and inside:
            i += 1
        elif c == '"':
            inside = not inside
        elif not inside and c in "(<":
            deep += 1
        elif not inside and c in ")>":
            deep = max(0, deep - 1)
        elif not inside and not deep and c in ",;":
            out.append(text[start:i])
            start = i + 1
        i += 1
    return [t.strip() for t in out + [text[start:]] if t.strip()]


def people(text, most=100):
    """A list of addresses as one line: Ann <ann@example.com>, bob@example.com"""
    out = []
    for one in split(text)[:most]:
        name, address = sender(one)
        if address:
            out.append(written(name, address))
    return ", ".join(out)


def written(name, address):
    name = name.replace('"', "'").replace("<", "(").replace(">", ")")
    if name == address or not name:
        return address
    return f'"{name}" <{address}>' if re.search(r"[,;()@]", name) else f"{name} <{address}>"


def when(text):
    """ "Sat, 26 Dec 2026 14:05:10 +0200" as "26 Dec 14:05", the time where it was written."""
    m = re.search(r"(\d{1,2}) ([A-Z][a-z]{2}) \d{4} (\d{1,2}:\d{2})", text)
    return f"{m.group(1)} {m.group(2)} {m.group(3)}" if m else ""


def date(text):
    """The same as "2026-12-26 14:05", which can be sorted; "" if it is none."""
    m = re.search(r"(\d{1,2})[ -]([A-Z][a-z]{2})[ -](\d{4}) (\d{1,2}):(\d{2})", text)
    return f"{m.group(3)}-{MONTHS.index(m.group(2)) + 1:02}-{int(m.group(1)):02} {int(m.group(4)):02}:{m.group(5)}" if m and m.group(2) in MONTHS else ""


def zone(text):
    """The "+0200" at the end of a date, or None."""
    m = re.search(r"\d:\d\d ([+-](?:0\d|1[0-4])[0-5]\d)\b", text)
    return m.group(1) if m else None


# ---- what an IMAP server answers ----
TOKEN = re.compile(rb'\s*(?:([()])|"((?:[^"\\]|\\.)*)"|((?:[^\s()"\[]|\[[^\]]*\]?)+))')


def tree(answer):
    """An answer, [line, literal, line, ...], as lists of bytes and lists; NIL is None."""
    out, open_ = [], []
    now = out
    for i, piece in enumerate(answer):
        if i % 2:
            now.append(piece)
            continue
        if i + 1 < len(answer):
            piece = piece[:piece.rfind(b"{")]
        at = 0
        while True:
            m = TOKEN.match(piece, at)
            if not m:
                break
            at = m.end()
            if m.group(1) == b"(":
                if len(open_) > 40:
                    raise ValueError("too deep")
                open_.append(now)
                now.append([])
                now = now[-1]
            elif m.group(1):
                if not open_:
                    raise ValueError("brackets")
                now = open_.pop()
            elif m.group(2) is not None:
                now.append(re.sub(rb"\\(.)", rb"\1", m.group(2)))
            else:
                now.append(None if m.group(3).upper() == b"NIL" else m.group(3))
    return out


def fields(answer):
    """{name: value} of "* 5 FETCH (UID 7 FLAGS (...) ...)", or {} for another answer."""
    words = tree(answer)
    if len(words) < 4 or not isinstance(words[2], bytes) or words[2].upper() != b"FETCH" or not isinstance(words[3], list):
        return {}
    pairs = words[3]
    return {pairs[i].decode("ascii", "replace").upper(): pairs[i + 1] for i in range(0, len(pairs) - 1, 2) if isinstance(pairs[i], bytes)}


def text_of(value, most=200):
    return value.decode("utf-8", "replace")[:most] if isinstance(value, bytes) else ""


def parameters(value):
    out = {}
    if isinstance(value, list):
        for i in range(0, len(value) - 1, 2):
            out[text_of(value[i]).lower()] = text_of(value[i + 1], 1000)
    return out


def file_name(*among):
    """The name of an attachment; also the newer way to write it: filename*0*=utf-8''%CE%91..."""
    for values, name in among:
        if name in values:
            return safe_name(plain(values[name]))
        keys = [name + "*"] + [f"{name}*{n}{star}" for n in range(20) for star in ("*", "")]
        pieces = [(values[k], k[-1] == "*") for k in keys if k in values]
        if pieces:
            charset, out = "utf-8", b""
            for i, (text, coded) in enumerate(pieces):
                if coded:
                    if i == 0 and text.count("'") >= 2:
                        charset, _, text = text.split("'", 2)
                    out += re.sub(rb"%([0-9A-Fa-f]{2})", lambda h: bytes([int(h.group(1), 16)]), text.encode())
                else:
                    out += text.encode()
            return safe_name(plain(in_utf8(out, charset or "utf-8")))
    return ""


def safe_name(name):
    """A name for a file here: no folders, not hidden, not too long."""
    name = re.sub(r'[/\\:*?"<>|]+', "-", HIDDEN.sub(" ", name)).strip().lstrip(".- ")
    stem, dot, end = name.rpartition(".")
    if not dot or len(end) > 10:
        stem, end = name, ""
    while len((stem + "." + end).encode()) > 60:
        stem = stem[:-1]
    return stem + ("." + end if end else "")


def other_name(name, taken):
    """This name, or "name 2.txt" if it is among those that are taken; it is added to them."""
    stem, dot, end = name.rpartition(".")
    new = name
    for n in range(2, 1000):
        if new.lower() not in taken:
            break
        new = f"{stem} {n}.{end}" if stem else f"{name} {n}"
    taken.add(new.lower())
    return new


class Part:
    def __init__(self, number, kind, charset, encoding, size, name, attached, ident=""):
        self.ident = ident                      # what a page calls it: <img src="cid:...">
        self.number, self.kind, self.charset, self.encoding, self.size, self.name, self.attached = number, kind, charset, encoding, size, name, attached


def parts(structure, number="", deep=0):
    """The Parts of a BODYSTRUCTURE, in their order; those of a message inside the message are one."""
    if not isinstance(structure, list) or not structure or deep > 20:
        return []
    if isinstance(structure[0], list):
        out = []
        for i, s in enumerate(structure):
            if not isinstance(s, list) or len(out) > 100:
                break
            out += parts(s, f"{number}.{i + 1}" if number else str(i + 1), deep + 1)
        return out
    if len(structure) < 7:
        return []
    kind = (text_of(structure[0], 40) + "/" + text_of(structure[1], 80)).lower()
    values = parameters(structure[2])
    at = 9 if kind.startswith("text/") else 11 if kind == "message/rfc822" else 8
    place = structure[at] if len(structure) > at and isinstance(structure[at], list) and structure[at] else [b"", None]
    more = parameters(place[1]) if len(place) > 1 else {}
    name = file_name((more, "filename"), (values, "name"))
    attached = text_of(place[0]).lower() == "attachment" or bool(name) or kind == "message/rfc822"
    size = int(structure[6]) if isinstance(structure[6], bytes) and structure[6].isdigit() else 0
    return [Part(number or "1", kind, values.get("charset", ""), text_of(structure[5]).lower(), size, name, attached, HIDDEN.sub("", text_of(structure[3])).strip().strip("<>"))]


def chosen(all):
    """(the part that is the text of a message, or None; the attachments)"""
    texts = [p for p in all if p.kind.startswith("text/") and not p.attached]
    text = next((p for p in texts if p.kind == "text/plain"), None) or next((p for p in texts if p.kind == "text/html"), None) or (texts[0] if texts else None)
    files = [p for p in all if p.attached and p is not text]
    for i, p in enumerate(files):
        p.name = p.name or ("message" if p.kind == "message/rfc822" else "file") + f" {i + 1}." + ("eml" if p.kind == "message/rfc822" else safe_name(p.kind.partition("/")[2]) or "bin")
    return text, files


def page(all):
    """The part that is the message as a page (HTML), or None."""
    return next((p for p in all if p.kind == "text/html" and not p.attached), None)


def content(data, encoding):
    return base64(data) if encoding == "base64" else quoted(data) if encoding == "quoted-printable" else data


def body(data, part):
    """The text of a part, for a screen."""
    text = in_utf8(content(data, part.encoding), part.charset).replace("\r\n", "\n").replace("\r", "\n")
    if part.kind == "text/html":
        text = from_html(text)
    return UNSEEN.sub("", text).replace("\u00a0", " ").strip("\n") + "\n"


def from_html(text):
    """What a page says, without how it looks. Where a link leads is written behind it."""
    from html import unescape
    text = re.sub(r"(?is)<!--.*?-->", "", text)
    text = re.sub(r"(?is)<(style|script|head|title)\b.*?</\1\s*>", "", text)
    text = re.sub(r"\s+", " ", text)
    out, link, at = [], None, 0
    for m in re.finditer(r"<(/?)([a-zA-Z][a-zA-Z0-9]*)([^>]*)>|<[^>]*>", text):
        out.append(text[at:m.start()])
        at, tag = m.end(), (m.group(2) or "").lower()
        if tag in ("br", "tr", "hr"):
            out.append("\n")
        elif tag in ("p", "div", "table", "ul", "ol", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6"):
            out.append("\n\n" if tag not in ("div", "table") else "\n")
        elif tag == "li" and not m.group(1):
            out.append("\n- ")
        elif tag == "td" and m.group(1):
            out.append(" ")
        elif tag == "a" and not m.group(1):
            to = re.search(r"""href\s*=\s*["']?(https?://[^"'\s>]+)""", m.group(3))
            link = (to.group(1), len(out)) if to else None
        elif tag == "a" and link:
            said = "".join(out[link[1]:]).strip()
            if unescape(link[0]) not in unescape(said) and len(link[0]) < 300:
                out.append(f" <{link[0]}>")
            link = None
    out.append(text[at:])
    text = unescape("".join(out))
    lines = [re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")


# ---- names of folders: IMAP has its own way to write other alphabets, &A5EDwQ- ----
def folder_name(coded):
    def one(m):
        if not m.group(1):
            return "&"
        data = base64(m.group(1).replace(",", "/").encode())
        return "".join(chr(data[i] << 8 | data[i + 1]) for i in range(0, len(data) - 1, 2))
    return re.sub(r"&([^-]*)-", one, coded)


# ---- new messages ----
def in_words(text):
    """A header's text, coded if it isn't ASCII."""
    if all(" " <= c <= "~" for c in text) and "=?" not in text:
        return text
    out, piece = [], ""
    for c in text:
        if len((piece + c).encode()) > 42:      # a coded word has at most 75 characters
            out.append(piece)
            piece = ""
        piece += c
    return "\r\n ".join(f"=?utf-8?B?{b2a_base64(p.encode()).decode().strip()}?=" for p in out + [piece])


def addresses(text):
    """[(name, address)] of what somebody has typed; ValueError if one of them is none."""
    out = []
    for one in split(text):
        name, address = sender(one)
        if not ADDRESS.match(address):
            raise ValueError(f"{one[:60]} is no mail address")
        out.append(("" if name == address else name, address))
    return out


def compose(sender, to, cc, subject, text, date, number, reply="", references="", bcc=()):
    """The bytes of a message. sender, to, cc, bcc: [(name, address)]; bcc only for a draft, as everybody can read it. number: something that no other message has."""
    def listed(all):
        out = []
        for name, address in all:
            coded = in_words(name)
            if coded == name:
                coded = '"' + name.replace("\\", "").replace('"', "'") + '"'
            out.append(f"{coded} <{address}>" if name else address)
        return ",\r\n ".join(out)
    ids = lambda s: " ".join(re.findall(r"<[!-;=?-~]+>", s))
    clean = lambda s: HIDDEN.sub(" ", s).strip()
    head = [("From", listed([(clean(n), a) for n, a in sender])), ("To", listed([(clean(n), a) for n, a in to])), ("Cc", listed([(clean(n), a) for n, a in cc])), ("Bcc", listed([(clean(n), a) for n, a in bcc])),
            ("Subject", in_words(clean(subject))), ("Date", date), ("Message-ID", f"<{number}@{sender[0][1].rpartition('@')[2]}>"),
            ("In-Reply-To", ids(reply)), ("References", "\r\n ".join(list(dict.fromkeys(ids(references + " " + reply).split()))[-20:])),
            ("MIME-Version", "1.0"), ("Content-Type", "text/plain; charset=utf-8")]
    data = text.replace("\r\n", "\n").rstrip("\n").replace("\n", "\r\n").encode() + b"\r\n"
    if all(b < 128 for b in data) and max(map(len, data.split(b"\r\n"))) < 900:
        head.append(("Content-Transfer-Encoding", "7bit"))
    else:
        head.append(("Content-Transfer-Encoding", "base64"))
        data = b"\r\n".join(b2a_base64(data[i:i + 57]).strip() for i in range(0, len(data), 57)) + b"\r\n"
    return "".join(f"{name}: {value}\r\n" for name, value in head if value).encode() + b"\r\n" + data


class Long:
    """A message with attachments, in pieces, as there may not be room for all of it: len() is known before, and each piece
    begins a new line. data: from compose(). files: [(path, name, bytes in it)]. mark: something that is nowhere in it."""

    def __init__(self, data, files, mark):
        head, _, text = data.partition(b"\r\n\r\n")
        at = head.rfind(b"Content-Type:")
        line = f"\r\n--{mark}\r\n".encode()
        self.pieces = [head[:at] + f'Content-Type: multipart/mixed; boundary="{mark}"\r\n'.encode() + line + head[at:] + b"\r\n\r\n" + text]
        for path, name, size in files:
            self.pieces += [line + about_file(name), (path, size)]
        self.pieces.append(f"\r\n--{mark}--\r\n".encode())
        self.size = sum(len(p) if isinstance(p, bytes) else self.coded(p[1]) for p in self.pieces)

    def coded(self, size):
        """How long a file is in base64, in lines of 76."""
        return size // 57 * 78 + ((size % 57 + 2) // 3 * 4 + 2 if size % 57 else 0)

    def __len__(self):
        return self.size

    def __iter__(self):
        for piece in self.pieces:
            if isinstance(piece, bytes):
                yield piece
                continue
            path, left = piece
            with open(path, "rb") as f:
                while left:
                    data = f.read(min(left, 57 * 256))
                    if not data:
                        raise OSError("an attachment has become shorter")
                    while len(data) % 57 and len(data) < left:      # only the last line may be shorter
                        more = f.read(min(left - len(data), 57 - len(data) % 57))
                        if not more:
                            raise OSError("an attachment has become shorter")
                        data += more
                    left -= len(data)
                    yield b"".join(b2a_base64(data[i:i + 57])[:-1] + b"\r\n" for i in range(0, len(data), 57))


def about_file(name):
    """The header of an attachment. Its name in two ways if it isn't ASCII: some programs know only one."""
    from mimetypes import guess_type
    name = safe_name(name) or "file"
    kind, packed = guess_type("/" + name)
    if packed or not re.match(r"[a-z]+/[a-z0-9.+-]+$", kind or "") or kind.startswith(("message/", "multipart/")):
        kind = "application/octet-stream"
    if all(" " <= c <= "~" for c in name):
        first = second = f'"{name}"'
    else:
        first = '"' + in_words(name) + '"'
        second = "utf-8''" + "".join(chr(b) if chr(b).isalpha() and b < 128 or 48 <= b <= 57 or b in b"._-" else f"%{b:02X}" for b in name.encode())
    return (f"Content-Type: {kind};\r\n name={first}\r\nContent-Disposition: attachment;\r\n filename{'*' if second[0] != '\"' else ''}={second}\r\n"
            "Content-Transfer-Encoding: base64\r\n\r\n").encode()


def dated(t, zone):
    """time.localtime() as "Wed, 30 Dec 2026 01:20:00 +0200"."""
    return "%s, %d %s %d %02d:%02d:%02d %s" % (DAYS[t[6]], t[2], MONTHS[t[1] - 1], t[0], t[3], t[4], t[5], zone or "-0000")
