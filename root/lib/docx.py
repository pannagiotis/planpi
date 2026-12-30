"""Reads and writes .docx files, the documents of Word and LibreOffice: a zip archive with XML inside.

    document, lost = docx.read(data)        # lost: names of what was in it and isn't in the document
    data = docx.write(document)

They keep text, fonts, sizes, colors, alignment, titles, lists, pictures and pages; not tables and notes."""
import html
import io
import re
import struct
from binascii import crc32

import _image
import deflate
from document import A4, BOLD, COLOR, FONT, HOLDER, ITALIC, MAX_LEVEL, PICTURE, PLAIN, SIZE, STRIKE, STYLES, UNDERLINE, Document, Paragraph, Picture

MAX_FILE = 14 << 20                                 # unpacked: a small file can hold a huge one
MAX_PICTURES = 10 << 20                             # all pictures of a document together
MEDIA = "word/media/"


class Unreadable(Exception):
    pass


# ---- zip ----
def unzip(data, wanted):
    """{name: bytes} of the files in an archive for which wanted(name). Pictures for which there is no room are left out."""
    end = data.rfind(b"PK\5\6")
    if end < 0 or end + 22 > len(data):
        raise Unreadable("not a .docx file")
    count, _, at = struct.unpack("<HII", data[end + 10:end + 20])
    out, room, for_pictures = {}, MAX_FILE, MAX_PICTURES
    for _ in range(count):
        if data[at:at + 4] != b"PK\1\2" or at + 46 > len(data):
            raise Unreadable("the file is damaged")
        flags, method, _, _, _, packed, size, n, extra, comment = struct.unpack("<HHHHIIIHHH", data[at + 8:at + 34])
        local, = struct.unpack("<I", data[at + 42:at + 46])
        name = data[at + 46:at + 46 + n].decode("utf-8", "replace")
        at += 46 + n + extra + comment
        if not wanted(name):
            continue
        if flags & 1:
            raise Unreadable("the file has a password")
        if data[local:local + 4] != b"PK\3\4" or local + 30 > len(data):
            raise Unreadable("the file is damaged")
        n, extra = struct.unpack("<HH", data[local + 26:local + 30])
        body = data[local + 30 + n + extra:local + 30 + n + extra + packed]
        picture = name.startswith(MEDIA)
        if picture and max(size, packed) > for_pictures:
            continue
        if method == 8:
            try:
                with deflate.DeflateIO(io.BytesIO(body), deflate.RAW, 15) as f:
                    body = f.read((for_pictures if picture else room) + 1)
            except (OSError, EOFError):
                raise Unreadable("the file is damaged")
        elif method:
            raise Unreadable("the file is packed in an unknown way")
        if picture:
            if len(body) <= for_pictures:
                for_pictures -= len(body)
                out[name] = body
            continue
        room -= len(body)
        if room < 0:
            raise Unreadable("the document is too large")
        out[name] = body
    return out


def make_zip(files):
    out, index, at = [], [], 0
    for name, body in files:
        name = name.encode()
        packed, method = body, 0
        if not name.startswith(MEDIA.encode()):     # pictures are packed already
            packed = io.BytesIO()
            with deflate.DeflateIO(packed, deflate.RAW, 12) as f:
                f.write(body)
            packed, method = packed.getvalue(), 8
            if len(packed) >= len(body):
                packed, method = body, 0
        # Without a time: 1 January 1980, the first one there is.
        head = struct.pack("<HHHHHIIIH", 20, 0x800, method, 0, 33, crc32(body), len(packed), len(body), len(name))
        out += [b"PK\3\4" + head + b"\0\0" + name, packed]
        index.append(b"PK\1\2\x14\0" + head + b"\0\0" + struct.pack("<HHHII", 0, 0, 0, 0, at) + name)
        at += 30 + len(name) + len(packed)
    size = sum(len(i) for i in index)
    return b"".join(out + index) + b"PK\5\6" + struct.pack("<HHHHIIH", 0, 0, len(index), len(index), size, at, 0)


# ---- reading ----
TAG = re.compile(r"<(/?)(?:\w+:)?(\w+)([^>]*)>([^<]*)")
ATTRIBUTE = re.compile(r"([\w:]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
SKIPPED = {"Fallback": None, "del": None, "instrText": None, "moveFrom": None, "tblPr": None,
           "tblGrid": None, "tcPr": None, "trPr": None, "rPrChange": None, "pPrChange": None, "sectPrChange": None, "oMath": "formulas", "sdtPr": None}
LOST = {"tbl": "tables", "footnoteReference": "footnotes", "endnoteReference": "endnotes", "hyperlink": "links", "headerReference": "headers",
        "footerReference": "footers", "commentReference": "comments", "ins": "tracked changes", "AlternateContent": "drawings"}


def tags(data):
    """(closing?, name, attributes, empty?, the text after it); comments and declarations are left out."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16")
    else:
        text = data.decode("utf-8", "replace")
    for m in TAG.finditer(text):
        close, name, rest, after = m.groups()
        yield close == "/", name, rest, rest[-1:] == "/", after


def attributes(text):
    return {name.rpartition(":")[2]: html.unescape(a or b or "") for name, a, b in ATTRIBUTE.findall(text)} if "=" in text else {}


def whole(text, default=0):
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return default


def on(a):
    return a.get("val", "1") not in ("0", "false", "off", "none")


def read_look(look, name, a, theme):
    """Takes one property of a run into a dictionary."""
    if name in ("b", "i", "strike"):
        look[{"b": BOLD, "i": ITALIC, "strike": STRIKE}[name]] = on(a)
    elif name == "u":
        look[UNDERLINE] = on(a)
    elif name == "sz":
        look[SIZE] = max(2, min(whole(a.get("val"), 22), 600))
    elif name == "color":
        c = a.get("val", "auto")
        look[COLOR] = "#" + c.upper() if re.match("[0-9A-Fa-f]{6}$", c) and c != "000000" else ""
    elif name == "rFonts":
        font = a.get("ascii") or a.get("hAnsi") or theme.get((a.get("asciiTheme") or a.get("hAnsiTheme") or "")[:5])
        if font:
            look[FONT] = " ".join(font.split())[:60]


def read_shape(shape, name, a):
    """The same for a property of a paragraph."""
    if name == "jc":
        shape["align"] = {"center": "center", "right": "right", "end": "right", "both": "justify", "distribute": "justify"}.get(a.get("val"), "left")
    elif name == "spacing" and "line" in a and a.get("lineRule", "auto") == "auto":
        shape["spacing"] = max(50, min(whole(a["line"], 240) * 100 // 240, 500))
    elif name == "ind":
        shape["indent"] = max(0, min(round(whole(a.get("left", a.get("start"))) / 15 / 28), MAX_LEVEL))
    elif name == "pageBreakBefore":
        shape["new_page"] = on(a)
    elif name == "ilvl":
        shape["level"] = max(0, min(whole(a.get("val")), MAX_LEVEL))
    elif name == "numId":
        shape["list"] = a.get("val")


class Reader:
    def __init__(self, data):
        files = unzip(data, lambda n: n in ("word/document.xml", "word/styles.xml", "word/numbering.xml", "word/theme/theme1.xml", "word/_rels/document.xml.rels")
                      or n.startswith(MEDIA))
        if "word/document.xml" not in files:
            raise Unreadable("not a .docx file")
        self.lost, self.theme, self.styles, self.lists = set(), {}, {}, {}
        self.default = {FONT: "Times New Roman", SIZE: 20}, {}
        if "word/theme/theme1.xml" in files:
            self.read_theme(files["word/theme/theme1.xml"])
        if "word/styles.xml" in files:
            self.read_styles(files["word/styles.xml"])
        if "word/numbering.xml" in files:
            self.read_lists(files["word/numbering.xml"])
        self.files, self.links, self.pictures = files, {}, {}
        for _, name, rest, _, _ in tags(files.get("word/_rels/document.xml.rels", b"")):
            if name == "Relationship":
                a = attributes(rest)
                target = a.get("Target", "")
                self.links[a.get("Id")] = target[1:] if target[:1] == "/" else "word/" + target
        self.page = list(A4)
        self.paragraphs = []
        self.read_text(files["word/document.xml"])

    def read_theme(self, data):
        kind = None
        for close, name, rest, _, _ in tags(data):
            if name in ("majorFont", "minorFont"):
                kind = None if close else name[:5]
            elif name == "latin" and kind and kind not in self.theme:
                self.theme[kind] = attributes(rest).get("typeface")

    def read_styles(self, data):
        style = None                                # (name, the one it is based on, look, shape)
        for close, name, rest, _, _ in tags(data):
            if name in ("docDefaults", "style"):
                if close:
                    style = None
                elif name == "docDefaults":
                    style = ["", None] + list(self.default)
                else:
                    a = attributes(rest)
                    style = self.styles[a.get("styleId", "")] = ["", None, {}, {}]
                    if a.get("type") == "paragraph" and on({"val": a.get("default", "0")}):
                        self.usual = a.get("styleId", "")
            elif style and not close:
                a = attributes(rest)
                if name == "name":
                    style[0] = a.get("val", "").lower()
                elif name == "basedOn":
                    style[1] = a.get("val")
                else:
                    read_look(style[2], name, a, self.theme)
                    read_shape(style[3], name, a)

    usual = ""

    def style(self, name):
        """(the name of our style, look, shape) with all that it is based on."""
        chain, look, shape, ours = [], dict(self.default[0]), dict(self.default[1]), "Normal"
        while name in self.styles and len(chain) < 20:
            chain.append(self.styles[name])
            name = self.styles[name][1]
        for title, _, its_look, its_shape in reversed(chain):
            look.update(its_look)
            shape.update(its_shape)
        for s in STYLES:
            if chain and chain[0][0] == s.lower():
                ours = s
        return ours, look, shape

    def read_lists(self, data):
        kinds, current, level, number = {}, None, 0, None
        for close, name, rest, _, _ in tags(data):
            if close:
                continue
            a = attributes(rest) if name in ("abstractNum", "lvl", "numFmt", "num", "abstractNumId") else None
            if name == "abstractNum":
                current = kinds.setdefault(a.get("abstractNumId"), {})
            elif name == "lvl":
                level = whole(a.get("ilvl"))
            elif name == "numFmt" and current is not None:
                current.setdefault(level, "" if a.get("val") == "none" else "bullet" if a.get("val") == "bullet" else "number")
            elif name == "num":
                number, current = a.get("numId"), None
            elif name == "abstractNumId" and current is None:
                self.lists[number] = kinds.get(a.get("val"), {})

    def picture(self, found):
        """The Picture for what was in a drawing, or None. found: its link, size and description."""
        data = self.files.get(self.links.get(found.get("link")))
        if not data:
            self.lost.add("drawings" if not found.get("link") else "pictures")
            return None
        kind = self.links[found["link"]].rpartition(".")[2].lower()
        kind = kind if re.match("[a-z0-9]{1,5}$", kind) else "png"
        width, height = found.get("size", (0, 0))
        if width < 1 or height < 1:
            size = _image.size(data)
            width, height = size[:2] if size else (200, 150)
        return Picture(data, kind, width, height, found.get("about", ""))

    def look_into(self, found, name, a):
        """Takes what matters from an element inside a drawing."""
        if name == "extent":
            found["size"] = whole(a.get("cx")) // 9525, whole(a.get("cy")) // 9525
        elif name in ("blip", "imagedata"):
            link = a.get("embed") or a.get("id") or a.get("link")
            if "link" in found and link:
                self.lost.add("drawings")           # several in a group
            elif link:
                found["link"] = link
        elif name == "docPr":
            found["about"] = a.get("descr", "")[:1000]
        elif name == "srcRect" and any(whole(n) for n in a.values()):
            self.lost.add("how pictures are cut")
        elif name == "anchor":
            self.lost.add("free places of pictures")
        elif name == "shape" and "size" not in found:   # as Word wrote them before 2007
            size = {n: float(value) * {"pt": 4 / 3, "in": 96, "px": 1}[unit] for n, value, unit in
                    re.findall(r"(?:^|;)\s*(width|height):(\d{1,5}(?:\.\d*)?)(pt|in|px)", a.get("style", ""))}
            if len(size) == 2:
                found["size"] = int(size["width"]), int(size["height"])

    def read_text(self, data):
        inside, found = 0, {}                       # how deep in a drawing we are, and what is in it
        skip = depth = 0                            # the element that is being left out, and how deep in it we are
        known, broken = {}, False                   # broken: a new page began, without text yet
        text, runs, base, shape, look = None, [], {}, {}, {}
        ours, mark, in_look, in_shape, new_page = "Normal", None, False, False, False
        for close, name, rest, empty, after in tags(data):
            if depth:
                if name == skip and not empty:
                    depth += -1 if close else 1
                continue
            if name in SKIPPED:
                if not close:
                    if SKIPPED[name]:
                        self.lost.add(SKIPPED[name])
                    if not empty:
                        skip, depth = name, 1
                continue
            if name in ("drawing", "pict", "object"):
                if not close and not empty:
                    found = found if inside else {}
                    inside += 1
                    if name == "object":
                        self.lost.add("objects")
                elif close and inside:
                    inside -= 1
                    picture = not inside and text is not None and self.picture(found)
                    if picture:
                        text.append(HOLDER)
                        runs.append((1, (look or base, picture)))
                continue
            if inside:
                if not close:
                    self.look_into(found, name, attributes(rest))
                continue
            if name in LOST and not close:
                self.lost.add(LOST[name])
            if name == "p":
                if not close:
                    if text is not None:            # one inside another: not in what we read
                        self.finish(text, runs, mark, ours, shape, new_page)
                    if self.usual not in known:
                        known[self.usual] = self.style(self.usual)
                    ours, base, shape = known[self.usual]
                    shape, text, runs, mark = dict(shape), [], [], base
                if (close or empty) and text is not None:
                    if runs or not broken:
                        self.finish(text, runs, mark, ours, shape, new_page)
                        new_page = False
                    text, broken = None, False      # one that ends with a new page: the next one begins it
            elif text is None:
                if name == "pgSz" and not close:
                    a = attributes(rest)
                    self.page[0] = max(200, min((whole(a.get("w"), 11906) + 8) // 15, 4000))
                    self.page[1] = max(200, min((whole(a.get("h"), 16838) + 8) // 15, 4000))
                elif name == "pgMar" and not close:
                    a = attributes(rest)
                    self.page[2:] = [max(0, min((whole(a.get(n), 1440) + 8) // 15, 600)) for n in ("left", "top", "right", "bottom")]
            elif name == "pPr":
                in_shape = not close and not empty
            elif name == "r":
                look = base
            elif name == "rPr":
                in_look = not close and not empty
                if in_look:
                    look = dict(base)
                elif close and in_shape:
                    mark = look
            elif name == "t":
                if not close and after:
                    after = html.unescape(after).replace("\n", " ").replace("\t", " ").replace(HOLDER, " ")
                    text.append(after)
                    runs.append((len(after), look))
            elif close:
                continue
            elif name in ("tab", "br", "cr", "noBreakHyphen", "softHyphen", "sym"):
                if in_shape:
                    continue                        # where the tabs are
                a = attributes(rest)
                if name == "br" and a.get("type") == "page":
                    if text or runs:
                        self.finish(text, runs, mark, ours, shape, new_page)
                        text, runs = [], []
                    new_page = broken = True
                    continue
                char = {"tab": "\t", "noBreakHyphen": "\u2011", "softHyphen": "", "sym": "\u2022"}.get(name, "\n")
                text.append(char)
                runs.append((len(char), look))
            elif in_look:
                a = attributes(rest)
                if name == "rStyle" and a.get("val") in self.styles:
                    look.update(self.styles[a["val"]][2])
                read_look(look, name, a, self.theme)
            elif in_shape:
                a = attributes(rest)
                if name == "pStyle" and a.get("val") in self.styles:
                    s = a["val"]
                    if s not in known:
                        known[s] = self.style(s)
                    ours, base, its = known[s]
                    shape, mark = dict(its), base
                read_shape(shape, name, a)

        if new_page or not self.paragraphs:
            self.finish([], [], self.style(self.usual)[1], "Normal", {}, new_page)

    def finish(self, text, runs, mark, ours, shape, new_page):
        def make(look):
            return tuple(look.get(n, PLAIN[n]) for n in range(len(PLAIN)))
        made = {}
        out = []
        for count, look in runs:
            look, *picture = look if isinstance(look, tuple) else (look,)
            if id(look) not in made:
                made[id(look)] = make(look)
            out.append((count, made[id(look)] + tuple(picture)))
        text = "".join(c if c >= " " or c in "\n\t" else " " for c in "".join(text))
        kind = self.lists.get(shape.get("list"), {}).get(shape.get("level", 0), "") if shape.get("list", "0") != "0" else ""
        level = shape.get("level", 0) if kind else shape.get("indent", 0)
        self.paragraphs.append(Paragraph(text, out, make(mark or {}), ours, shape.get("align", "left"), kind, level, shape.get("spacing", 100),
                                         new_page or shape.get("new_page", False)))


def read(data):
    try:
        reader = Reader(data)
    except (struct.error, IndexError, KeyError, UnicodeError):
        raise Unreadable("the file is damaged")
    page = reader.page
    if page[0] - page[2] - page[4] < 100 or page[1] - page[3] - page[5] < 100:
        page = A4
    for n, p in enumerate(reader.paragraphs):       # no picture is larger than the page
        if HOLDER in p.text:
            reader.paragraphs[n] = p.looking(0, len(p.text), lambda look: look[:PICTURE] + tuple(
                picture.fitting(page[0] - page[2] - page[4], (page[1] - page[3] - page[5]) * 9 // 10) for picture in look[PICTURE:]))
    return Document(reader.paragraphs, tuple(page)), sorted(reader.lost)


# ---- writing ----
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
DRAWING = "http://schemas.openxmlformats.org/drawingml/2006/"
TYPES = {"jpg": "jpeg", "tif": "tiff", "svg": "svg+xml", "emf": "x-emf", "wmf": "x-wmf"}    # image/...
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
KIND = "application/vnd.openxmlformats-officedocument.wordprocessingml."


def escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def look_xml(look, base=None):
    """The properties in which a look differs from another."""
    out = []
    if not base or look[FONT] != base[FONT]:
        font = escape(look[FONT])
        out.append(f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/>')
    for n, tag in (BOLD, "b"), (ITALIC, "i"), (STRIKE, "strike"):
        if look[n] != (base[n] if base else False):
            out.append(f"<w:{tag}/>" if look[n] else f'<w:{tag} w:val="0"/>')
    if look[COLOR] != (base[COLOR] if base else ""):
        out.append(f'<w:color w:val="{look[COLOR][1:] or "auto"}"/>')
    if not base or look[SIZE] != base[SIZE]:
        out.append(f'<w:sz w:val="{look[SIZE]}"/><w:szCs w:val="{look[SIZE]}"/>')
    if look[UNDERLINE] != (base[UNDERLINE] if base else False):
        out.append(f'<w:u w:val="{"single" if look[UNDERLINE] else "none"}"/>')
    return "<w:rPr>" + "".join(out) + "</w:rPr>" if out else ""


def picture_xml(picture, link, number):
    size = f'cx="{picture.width * 9525}" cy="{picture.height * 9525}"'
    name = f'id="{number}" name="Picture {number}" descr="{escape(picture.about)}"'
    return (f'<w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent {size}/><wp:docPr {name}/><a:graphic xmlns:a="{DRAWING}main">'
            f'<a:graphicData uri="{DRAWING}picture"><pic:pic xmlns:pic="{DRAWING}picture"><pic:nvPicPr><pic:cNvPr {name}/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip r:embed="{link}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext {size}/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing>')


def paragraph_xml(p, number, link):
    """link(picture): (the id of its file, a number of its own)."""
    base, _, _ = STYLES[p.style]
    out = ["<w:p><w:pPr>"]
    if p.style != "Normal":
        out.append(f'<w:pStyle w:val="{p.style.replace(" ", "")}"/>')
    if p.new_page:
        out.append("<w:pageBreakBefore/>")
    if p.kind:
        out.append(f'<w:numPr><w:ilvl w:val="{p.level}"/><w:numId w:val="{number}"/></w:numPr>')
    if p.spacing != 115:
        out.append(f'<w:spacing w:line="{p.spacing * 240 // 100}" w:lineRule="auto"/>')
    if p.level and not p.kind:
        out.append(f'<w:ind w:left="{p.level * 420}"/>')
    if p.align != "left":
        out.append(f'<w:jc w:val="{"both" if p.align == "justify" else p.align}"/>')
    out.append(look_xml(p.mark, base) + "</w:pPr>")
    at = 0
    for count, look in p.runs:
        out.append("<w:r>" + look_xml(look, base))
        if len(look) > PICTURE:
            out += [picture_xml(look[PICTURE], *link(look[PICTURE])) for _ in range(count)] + ["</w:r>"]
            at += count
            continue
        for part in re.split("([\n\t])", p.text[at:at + count]):
            if part in ("\n", "\t"):
                out.append("<w:br/>" if part == "\n" else "<w:tab/>")
            elif part:
                out.append(f'<w:t xml:space="preserve">{escape(part)}</w:t>')
        out.append("</w:r>")
        at += count
    out.append("</w:p>")
    return "".join(out)


def styles_xml():
    out = [HEAD, f"<w:styles {W}><w:docDefaults><w:rPrDefault>{look_xml(PLAIN)}</w:rPrDefault><w:pPrDefault/></w:docDefaults>"]
    for name, (look, before, after) in STYLES.items():
        usual = name == "Normal"
        level = f'<w:outlineLvl w:val="{int(name[-1]) - 1}"/>' if name[-1].isdigit() else ""
        out.append(f'<w:style w:type="paragraph" {"w:default=" + chr(34) + "1" + chr(34) + " " if usual else ""}w:styleId="{name.replace(" ", "")}"><w:name w:val="{name.lower() if level else name}"/>'
                   + ("" if usual else '<w:basedOn w:val="Normal"/><w:next w:val="Normal"/>') + "<w:qFormat/><w:pPr>" + ("<w:keepNext/>" if level else "")
                   + f'<w:spacing w:before="{before * 15}" w:after="{after * 15}" w:line="276" w:lineRule="auto"/>{level}</w:pPr>' + look_xml(look, PLAIN) + "</w:style>")
    return "".join(out) + "</w:styles>"


def lists_xml(numbered):
    """List 1 has bullets; 2 and so on are numbered, each from 1."""
    out = [HEAD, f"<w:numbering {W}>"]
    for kind in 0, 1:
        out.append(f'<w:abstractNum w:abstractNumId="{kind}"><w:multiLevelType w:val="hybridMultilevel"/>')
        for level in range(9):
            shape = ("lowerLetter" if level % 3 == 1 else "decimal", f"%{level + 1}.") if kind else ("bullet", "\u2022\u25cb\u25aa"[level % 3])
            out.append(f'<w:lvl w:ilvl="{level}"><w:start w:val="1"/><w:numFmt w:val="{shape[0]}"/><w:lvlText w:val="{shape[1]}"/><w:lvlJc w:val="left"/>'
                       f'<w:pPr><w:ind w:left="{(level + 1) * 420}" w:hanging="300"/></w:pPr></w:lvl>')
        out.append("</w:abstractNum>")
    out.append('<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>')
    for n in range(2, numbered + 2):
        start = "".join(f'<w:lvlOverride w:ilvl="{level}"><w:startOverride w:val="1"/></w:lvlOverride>' for level in range(9))
        out.append(f'<w:num w:numId="{n}"><w:abstractNumId w:val="1"/>{start}</w:num>')
    return "".join(out) + "</w:numbering>"


def write(document):
    body, numbered, in_list = [], 0, False
    media, count = {}, 0                            # {id of the data: (link, name, data)}: every file once

    def link(picture):
        nonlocal count
        count += 1
        if id(picture.data) not in media:
            n = len(media) + 1
            media[id(picture.data)] = f"rId{n + 10}", f"media/image{n}.{picture.kind}", picture.data
        return media[id(picture.data)][0], count

    for p in document.paragraphs:
        if p.kind and not in_list:
            numbered += 1                           # a new list, which counts from 1
        in_list = bool(p.kind)
        body.append(paragraph_xml(p, 1 if p.kind == "bullet" else numbered + 1, link))
    w, h, left, top, right, bottom = (n * 15 for n in document.page)
    if document.page == A4:
        w, h = 11906, 16838
    text = (HEAD + f'<w:document {W} xmlns:r="{REL}" xmlns:wp="{DRAWING}wordprocessingDrawing"><w:body>' + "".join(body) + f'<w:sectPr><w:pgSz w:w="{w}" w:h="{h}"/><w:pgMar w:top="{top}" w:right="{right}" '
            f'w:bottom="{bottom}" w:left="{left}" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr></w:body></w:document>')
    types = "".join(f'<Override PartName="/word/{part}.xml" ContentType="{KIND}{kind}+xml"/>' for part, kind in
                    (("document", "document.main"), ("styles", "styles"), ("numbering", "numbering")))
    types = "".join(f'<Default Extension="{kind}" ContentType="image/{TYPES.get(kind, kind)}"/>' for kind in sorted({name.rpartition(".")[2] for _, name, _ in media.values()})) + types
    links = "".join(f'<Relationship Id="{n}" Type="{REL}/image" Target="{name}"/>' for n, name, _ in media.values())
    parts = (("[Content_Types].xml", HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" '
              'ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>' + types + "</Types>"),
             ("_rels/.rels", HEAD + f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{REL}/officeDocument" Target="word/document.xml"/></Relationships>'),
             ("word/document.xml", text), ("word/styles.xml", styles_xml()), ("word/numbering.xml", lists_xml(numbered)),
             ("word/_rels/document.xml.rels", HEAD + f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{REL}/styles" Target="styles.xml"/>'
              f'<Relationship Id="rId2" Type="{REL}/numbering" Target="numbering.xml"/>{links}</Relationships>'))
    return make_zip([(name, text.encode()) for name, text in parts] + [("word/" + name, data) for _, name, data in media.values()])
