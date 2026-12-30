"""writer [file]: writes documents with titles, lists, fonts, pictures and pages, and keeps them as .docx, which Word and LibreOffice open too."""
import os
import sys
import time

import _image
import docx
import gallery
import planpi
from choosing import choose
from document import (BOLD, COLOR, FONT, GAP, HOLDER, ITALIC, MAX_LEVEL, PICTURE, SIZE, STRIKE, STYLES, UNDERLINE, Document, Paragraph, Picture,
                      changed, outline)
from planpi import CTRL, DELETE, DOWN, END, F1, HOME, LEFT, PAGE_DOWN, PAGE_UP, RIGHT, SHIFT, UP
from saving import failure, stamp
from window import Window, change, dialog

CLIPBOARD = "/clipboard"
FOLDER = "/home/documents"
KINDS = "Documents and texts", (".docx", ".txt")
FONTS = "Arial", "Times New Roman", "Courier New"
SIZES = 8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 36, 48, 72
COLORS = {"Black": "", "Grey": "#707880", "Red": "#C0302C", "Orange": "#C8641E", "Green": "#1E7B34", "Blue": "#1F54C4", "Purple": "#7A3EA8"}
ALIGNS = {"Left": "left", "Center": "center", "Right": "right", "Justify": "justify"}
LISTS = {"No list": "", "Bullets": "bullet", "Numbers": "number"}
SPACINGS = {"1.0": 100, "1.15": 115, "1.5": 150, "2.0": 200}
MENU = "Cut", "Copy", "Paste", "Select all", "Undo", "Redo", "Page break here"
PICTURE_MENU = "Cut", "Copy", "Paste", "Quarter of the page", "Half of the page", "All of the page", "Original size"
CORNER = 5                                          # half the size of the squares that make a picture larger
MAX_DRAWN = 12 << 20                                # memory for the pictures as the desktop gets them
TOP, BOTTOM = 72, 24                                # the parts above and below the text


def letter(c):
    return ord(c) - 96


def name_of(table, value, other=""):
    return next((k for k, v in table.items() if v == value), other)


class Writer:
    def __init__(self, path):
        self.w = None
        self.files, self.made = {}, 0               # {(id of the data, width, height): [picture, PPM file, its size, when it was drawn]}
        self.time = 0
        self.reset(Document())
        if path:
            self.read(path)
        self.w = w = Window("Writer", width=880, height=660, x=60, y=40)
        x = 8
        for name in "New", "Open", "Save", "Save as", None, "Undo", "Redo", None, "Find", "Replace", None, "Picture", "Page break":
            if name is None:
                x += 10
                continue
            w.add("button", name, x=x, y=6, width=len(name) * 8 + 16, height=28)
            x += len(name) * 8 + 20
        x = 8
        for name, width, items in (("style", 104, STYLES), ("font", 152, FONTS), ("size", 52, [str(n) for n in SIZES])):
            w.add("button", name, x=x, y=38, width=width, height=28, drop="|".join(items))
            x += width + 4
        for name in "B", "I", "U", "S":
            w.add("button", name, x=x, y=38, width=28, height=28)
            x += 31
        for name, width, items in ("color", 80, COLORS), ("align", 84, ALIGNS), ("list", 88, LISTS), ("spacing", 60, SPACINGS):
            w.add("button", name, x=x, y=38, width=width, height=28, drop="|".join(items))
            x += width + 4
        self.sheet = w.add("drawing", "text", x=0, y=TOP, width=0, height=-BOTTOM, background="#A4ABB6", menu="|".join(MENU))
        self.status = w.add("text", "status", x=8, y=-20, width=-16, height=16, color="grey")
        w.set(focus="text")
        self.draw()

    def reset(self, document, path=None, lost=()):
        self.document, self.path, self.lost = document, path, lost
        self.seen = stamp(path) if path else None
        self.cursor, self.anchor = (0, 0), None     # places: (paragraph, character)
        self.want = None                            # where Up and Down go, in pixels
        self.look = None                            # chosen for what will be typed here
        self.undos, self.redos = [], []             # [first paragraph, old ones, new ones, cursor before, after, typing?]
        self.changed, self.typing = False, False
        self.top, self.message, self.searched = 0, "", ""
        self.shown = {}                             # what the buttons say now
        self.drawn = None
        self.last_press = 0, None, 0
        self.resizing = self.frame = None           # a picture whose corner is being moved: (x, y) of the opposite one; its new area
        self.drop_pictures(0)

    # ---- files ----
    def read(self, path):
        lost = ()
        try:
            with open(path, "rb") as f:
                data = f.read()
            if data[:2] == b"PK":
                document, lost = docx.read(data)
            else:
                text = data.decode("utf-8").replace("\r\n", "\n")
                document = Document([Paragraph(line) for line in text.split("\n")])
        except FileNotFoundError:
            document = Document()
        except UnicodeError:
            return self.tell(f"{path} is neither a .docx file nor a UTF-8 text.")
        except docx.Unreadable as e:
            return self.tell(f"{path} can't be opened: {e}.")
        except OSError as e:
            return self.tell(f"Cannot open {path}: {'it is a folder' if e.errno == 21 else e}")
        except MemoryError:
            return self.tell(f"There is not enough memory for {path}.")
        self.reset(document, path, lost)
        if lost:
            self.message = "Not shown: " + ", ".join(lost)

    def tell(self, text):
        dialog("Writer", text)

    def save(self, new_name=False):
        """Returns whether the document is in its file now."""
        path, chosen = self.path, False
        if path and self.lost and not new_name:
            answer = dialog("Writer", f"{path} also has {', '.join(self.lost)},\nwhich Writer can't keep. Without them, save it as another file?",
                            ("Another file", "Replace", "Cancel"))
            if answer not in ("Another file", "Replace"):
                return False
            new_name = answer == "Another file"
        if new_name or not path:
            chosen = True
            if not path:
                os.makedirs(FOLDER, exist_ok=True)
            path = choose("Save as", "Save", os.path.dirname(path) if path else None, os.path.basename(path) if path else "Document.docx", KINDS, ".docx")
            if not path:
                return False
        if os.path.isdir(path) or not os.path.isdir(os.path.dirname(path)):
            self.tell(f"{path} is a folder." if os.path.isdir(path) else f"There is no folder {os.path.dirname(path)}.")
            return False
        now = stamp(path)
        if now and not chosen and now != self.seen:
            if dialog("Writer", f"{path} was changed by another program.\nReplace it?", ("Replace", "Cancel")) != "Replace":
                return False
        try:
            if path.lower().endswith(".docx"):
                data = docx.write(self.document)
            else:
                data = "\n".join(p.text for p in self.document.paragraphs).replace(HOLDER, "").encode()
            planpi.replace(path, None, data)
        except MemoryError:
            self.tell(f"There is not enough memory to save {path}. It is as it was before.")
            return False
        except OSError as e:
            self.tell(failure(path, e) + ".")
            return False
        self.path, self.seen, self.changed, self.lost = path, stamp(path), False, ()
        self.message = "Saved" if path.lower().endswith(".docx") else "Saved: only the text, without fonts and pictures"
        return True

    def may_leave(self):
        if not self.changed:
            return True
        name = os.path.basename(self.path) if self.path else "the new document"
        answer = dialog("Writer", f"Save the changes to {name}?", ("Save", "Don't save", "Cancel"))
        return answer == "Don't save" or answer == "Save" and self.save()

    def new(self):
        if self.may_leave():
            self.reset(Document())

    def open(self):
        if self.may_leave():
            path = choose("Open", folder=os.path.dirname(self.path) if self.path else None, kinds=KINDS)
            if path:
                self.read(path)

    # ---- changing the text ----
    def selection(self):
        if self.anchor is None or self.anchor == self.cursor:
            return None
        return min(self.anchor, self.cursor), max(self.anchor, self.cursor)

    def put(self, first, last, new, cursor, typing=False):
        """Puts new paragraphs in the place of first to last (without last), so that it can be undone."""
        before = self.cursor
        old = self.document.replace(first, last, new)
        u = self.undos[-1] if self.undos else None
        if typing and self.typing and u and u[5] and u[0] == first and len(u[2]) == len(new) == 1 and u[4] == before and u[5] < 40:
            u[2], u[4] = new, cursor
            u[5] += 1
        else:
            self.undos.append([first, old, new, before, cursor, int(typing)])
            del self.undos[:-500]
        self.redos.clear()
        self.cursor, self.anchor, self.want, self.look = cursor, None, None, None
        self.changed, self.typing = True, typing

    def again(self, back):
        """Undo, or redo."""
        stack, other = (self.undos, self.redos) if back else (self.redos, self.undos)
        self.typing = False
        if not stack:
            self.message = "Nothing to " + ("undo" if back else "redo")
            return
        u = stack.pop()
        other.append(u)
        first, old, new, before, after, _ = u
        self.document.replace(first, first + len(new if back else old), old if back else new)
        u[5] = 0
        self.cursor, self.anchor, self.want, self.look, self.changed = before if back else after, None, None, None, True

    def insert(self, new, typing=False):
        """Puts paragraphs where the cursor or the selection is; the first and last ones join what is there."""
        (p, i), (q, j) = self.selection() or (self.cursor, self.cursor)
        d = self.document.paragraphs
        head, tail = d[p].part(0, i), d[q].part(j, len(d[q].text))
        if len(new) == 1:
            new = [(head if head.text or not new[0].text or i else head).plus(new[0]).plus(tail)]
            cursor = p, i + len(new[0].text) - i - len(tail.text)
        else:
            last = new[-1]
            cursor = p + len(new) - 1, len(last.text)
            new = [head.plus(new[0]) if i else new[0] if new[0].text else head] + new[1:-1] + [last.plus(tail) if tail.text else last]
        self.put(p, q + 1, new, cursor, typing)

    def type_text(self, text, typing=False):
        """Text that looks like what is before the cursor, or as was chosen."""
        p, i = (self.selection() or (self.cursor,))[0]
        paragraph = self.document.paragraphs[p]
        look = self.look or paragraph.look_at(i if i or not paragraph.text else 1)
        self.insert([paragraph.like(line, [(len(line), look)], look, new_page=False) for line in text.split("\n")], typing)

    def type_char(self, c):
        p, i = self.cursor
        paragraph = self.document.paragraphs[p]
        start = paragraph.text[:i]
        if c == " " and not self.anchor and not paragraph.kind and start in ("*", "-", "1."):   # the beginning of a list
            rest = paragraph.part(i, len(paragraph.text))
            self.put(p, p + 1, [rest.but(kind="number" if start == "1." else "bullet", new_page=paragraph.new_page)], (p, 0))
            return
        self.type_text(c, True)

    def delete_selection(self):
        a, b = self.selection()
        d = self.document.paragraphs
        self.put(a[0], b[0] + 1, [d[a[0]].part(0, a[1]).plus(d[b[0]].part(b[1], len(d[b[0]].text)))], a)

    def enter(self):
        if self.selection():
            self.delete_selection()
        p, i = self.cursor
        paragraph = self.document.paragraphs[p]
        if paragraph.kind and not paragraph.text:   # the end of the list
            self.put(p, p + 1, [paragraph.but(kind="", level=0)], (p, 0))
            return
        tail = paragraph.part(i, len(paragraph.text)).but(new_page=False)
        if not tail.text and paragraph.style != "Normal":
            tail = Paragraph("", mark=STYLES["Normal"][0], spacing=paragraph.spacing)
        look = self.look
        self.put(p, p + 1, [paragraph.part(0, i), tail], (p + 1, 0))
        if paragraph.style == "Normal":
            self.look = look

    def erase(self, back, word=False):
        if self.selection():
            return self.delete_selection()
        p, i = self.cursor
        d = self.document.paragraphs
        paragraph = d[p]
        if back and not i and (paragraph.kind or paragraph.level or paragraph.new_page):
            what = {"kind": ""} if paragraph.kind else {"level": paragraph.level - 1} if paragraph.level else {"new_page": False}
            self.put(p, p + 1, [paragraph.but(**what)], self.cursor)
            return
        here = self.cursor
        self.move(LEFT if back else RIGHT, False, word)
        there, self.cursor = self.cursor, here
        a, b = min(here, there), max(here, there)
        if a != b:
            both = d[a[0]].part(0, a[1]).plus(d[b[0]].part(b[1], len(d[b[0]].text)))
            self.put(a[0], b[0] + 1, [both], a)

    # ---- how it looks ----
    def chosen(self):
        """The paragraphs that a button for paragraphs is about: (first, last + 1)."""
        a, b = self.selection() or (self.cursor, self.cursor)
        return a[0], b[0] + (0 if b[0] > a[0] and b[1] == 0 else 1)

    def shape(self, how):
        """Changes whole paragraphs with how(paragraph)."""
        first, last = self.chosen()
        cursor, anchor = self.cursor, self.anchor
        self.put(first, last, [how(p) for p in self.document.paragraphs[first:last]], cursor)
        self.anchor = anchor

    def current(self):
        """The look at the cursor, or of the beginning of the selection."""
        sel = self.selection()
        p, i = sel[0] if sel else self.cursor
        paragraph = self.document.paragraphs[p]
        if sel:
            i = min(i + 1, len(paragraph.text))
        return self.look or paragraph.look_at(i if i or not paragraph.text else 1)

    def set_look(self, **what):
        sel = self.selection()
        if not sel:
            p, i = self.cursor
            paragraph = self.document.paragraphs[p]
            look = changed(self.current(), **what)
            if paragraph.text:
                self.look, self.typing = look, False
            else:
                self.put(p, p + 1, [paragraph.like("", [], look)], self.cursor)
            return
        (p, i), (q, j) = sel
        cursor, anchor = self.cursor, self.anchor
        new = []
        for n in range(p, q + 1):
            paragraph = self.document.paragraphs[n]
            new.append(paragraph.looking(i if n == p else 0, j if n == q else len(paragraph.text), lambda look: changed(look, **what)))
        self.put(p, q + 1, new, cursor)
        self.anchor = anchor

    def toggle(self, name, index):
        self.set_look(**{name: not self.current()[index]})

    def set_style(self, style):
        look = STYLES[style][0]

        def restyle(p):
            old = STYLES[p.style][0]
            runs = [(n, look[:ITALIC] + (r[ITALIC], r[UNDERLINE], r[STRIKE]) + (look[COLOR] if r[COLOR] == old[COLOR] or look[COLOR] else r[COLOR],) + r[PICTURE:]) for n, r in p.runs]
            return p.like(p.text, runs, look, style=style, kind=p.kind if style == "Normal" else "")
        self.shape(restyle)

    def page_break(self):
        if self.selection():
            self.delete_selection()
        p, i = self.cursor
        paragraph = self.document.paragraphs[p]
        rest = paragraph.part(i, len(paragraph.text)).but(new_page=True)
        self.put(p, p + 1, [paragraph.part(0, i), rest] if i or not p else [rest], (p + 1, 0) if i or not p else (p, 0))

    # ---- pictures ----
    def room(self):
        """The largest size of a picture."""
        return self.document.width(), self.document.height() * 9 // 10

    def insert_picture(self, path=None, about=None):
        path = path or gallery.choose("Insert a picture")
        if not path:
            return
        used = {id(look[PICTURE].data): len(look[PICTURE].data) for p in self.document.paragraphs if HOLDER in p.text for _, look in p.runs if len(look) > PICTURE}
        try:
            if os.stat(path).st_size + sum(used.values()) > docx.MAX_PICTURES:
                return self.tell(f"There is no room for this picture: all pictures of a\ndocument together can have up to {docx.MAX_PICTURES >> 20} MB.")
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            return self.tell(f"Cannot open {path}.")
        size = _image.size(data)
        if not size:
            return self.tell("What was copied is not a picture that can be shown." if path == CLIPBOARD else f"{path} is not a picture that can be shown.")
        about = about or os.path.basename(path).rpartition(".")[0]
        picture = Picture(data, size[2], size[0], size[1], about).fitting(*self.room())
        p, i = (self.selection() or (self.cursor,))[0]
        paragraph = self.document.paragraphs[p]
        look = paragraph.look_at(i if i or not paragraph.text else 1)
        self.insert([paragraph.like(HOLDER, [(1, look + (picture,))], look, new_page=False)])

    def chosen_picture(self):
        """(paragraph, character, Picture) if exactly one picture is selected."""
        sel = self.selection()
        if sel and sel[0][0] == sel[1][0] and sel[1][1] - sel[0][1] == 1:
            p, i = sel[0]
            picture = self.document.paragraphs[p].picture(i)
            if picture:
                return p, i, picture

    def resize_picture(self, width, height):
        p, i, picture = self.chosen_picture()
        new = picture.sized(width, height).fitting(*self.room())
        if (new.width, new.height) != (picture.width, picture.height):
            cursor, anchor = self.cursor, self.anchor
            self.put(p, p + 1, [self.document.paragraphs[p].looking(i, i + 1, lambda look: look[:PICTURE] + (new,))], cursor)
            self.anchor = anchor

    def share_of_page(self, share):
        """Makes the selected picture that wide; None: as it was made."""
        _, _, picture = self.chosen_picture()
        size = _image.size(picture.data)
        width, height = size[:2] if size else (picture.width, picture.height)
        if share:
            width, height = self.document.width() * share, height * self.document.width() * share / width
        self.resize_picture(width, height)

    def file_of(self, picture):
        """The desktop draws PPM files: this makes one in the size on the page, when it is seen for the first time."""
        key = id(picture.data), picture.width, picture.height
        known = self.files.get(key)
        if not known:
            path = None
            self.made += 1
            try:
                ppm = _image.ppm(picture.data, picture.width, picture.height, 0xFFFFFF)
                path = f"{self.sheet.folder}/{self.made}.ppm"
                with open(path, "wb") as f:
                    f.write(ppm)
            except (ValueError, OSError, MemoryError):
                path = None
            known = self.files[key] = [picture, path, picture.width * picture.height * 3 if path else 0, 0]
        known[3] = self.time
        return known[1] and known[1].rpartition("/")[2]

    def drop_pictures(self, most):
        """Deletes the files that were not needed for the longest time."""
        total = sum(f[2] for f in self.files.values())
        for key, (_, path, size, when) in sorted(self.files.items(), key=lambda f: f[1][3]):
            if total <= most or most and when == self.time:
                break
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass
            total -= size
            del self.files[key]

    # ---- the clipboard: a file with the text; what it looks like stays here ----
    copied = None, None

    def copy(self):
        if self.selection():
            what = self.document.between(*self.selection())
            text = "\n".join(p.text for p in what).replace(HOLDER, "")
            planpi.replace(CLIPBOARD, None, text)
            Writer.copied = text, what
            self.message = "Copied"
            return True

    def cut(self):
        if self.copy():
            self.delete_selection()

    def paste(self):
        try:
            with open(CLIPBOARD) as f:
                text = f.read()
        except UnicodeError:                        # a picture, copied in the browser
            return self.insert_picture(CLIPBOARD, "Picture")
        except OSError:
            return
        if text == self.copied[0]:
            self.insert([p.but(new_page=False) for p in self.copied[1]])
        elif text:
            text = text.replace("\r\n", "\n")
            self.type_text("".join(c if c >= " " and c != HOLDER or c in "\n\t" else " " for c in text))

    # ---- finding ----
    def find(self, ask=True):
        if ask or not self.searched:
            what = dialog("Find", "Text (F3 finds the next one):", ("Find", "Cancel"), self.searched)
            if not what:
                return
            self.searched = what
        sel = self.selection()
        found = self.document.find(self.searched, sel[1] if sel else self.cursor)
        if found:
            self.anchor, self.cursor, self.want, self.look = found, (found[0], found[1] + len(self.searched)), None, None
        else:
            self.message = f"There is no {self.searched}"

    def replace(self):
        what = dialog("Replace", "Text to replace, everywhere:", ("Next", "Cancel"), self.searched)
        if not what:
            return
        by = dialog("Replace", f"Instead of {what}:", ("Replace all", "Cancel"), "")
        if by is None:
            return
        self.searched, count = what, 0
        d = self.document.paragraphs
        first = last = None
        new = []
        for n, p in enumerate(d):
            i = p.text.lower().find(what.lower())
            while i >= 0:
                p = p.part(0, i).plus(p.like(by, [(len(by), p.look_at(i + 1))])).plus(p.part(i + len(what), len(p.text)))
                count += 1
                i = p.text.lower().find(what.lower(), i + len(by))
            if p is not d[n]:
                first, last = n if first is None else first, n
            new.append(p)
        if count:
            self.put(first, last + 1, new[first:last + 1], (first, 0))
        self.message = f"Replaced {count} times"

    # ---- moving ----
    def go(self, place, select=False):
        if select and self.anchor is None:
            self.anchor = self.cursor
        elif not select:
            self.anchor = None
        self.cursor, self.look, self.typing = place, None, False

    def move(self, k, select=False, far=False):
        d = self.document.paragraphs
        p, i = self.cursor
        sel = self.selection()
        if sel and not select and not far and k in (LEFT, RIGHT):
            self.want = None
            return self.go(sel[0] if k == LEFT else sel[1])
        if k in (UP, DOWN, PAGE_UP, PAGE_DOWN):
            x, y, line = self.document.place(p, i)
            if self.want is None:
                self.want = x
            if k in (UP, DOWN):
                lines = d[p].lines
                n = lines.index(line) + (1 if k == DOWN else -1)
                if n < 0 or n >= len(lines):
                    p += 1 if k == DOWN else -1
                    if not 0 <= p < len(d):
                        return self.go(self.cursor, select)
                    lines = d[p].lay_out(self.document.width())
                    n = 0 if k == DOWN else len(lines) - 1
                place = p, d[p].character(lines[n], self.want - self.document.page[2])
            else:
                room = self.size()[1] - 40
                place = self.document.at(self.want, max(0, y + (room if k == PAGE_DOWN else -room)))
                self.top += room if k == PAGE_DOWN else -room
            return self.go(place, select)
        self.want = None
        text = d[p].text
        if k == HOME:
            place = (0, 0) if far else (p, d[p].lines[d[p].line_of(i)].start)
        elif k == END:
            line = d[p].lines[d[p].line_of(i)]
            end = line.end
            if end < len(text) or text[line.start:end].endswith("\n"):
                end -= 1
            place = (len(d) - 1, len(d[-1].text)) if far else (p, max(end, i))
        elif k == LEFT:
            if i:
                i -= 1
                while far and i and not (text[i] != " " and text[i - 1] in " \n\t"):
                    i -= 1
                place = p, i
            else:
                place = (p - 1, len(d[p - 1].text)) if p else (0, 0)
        elif i < len(text):
            i += 1
            while far and i < len(text) and not (text[i] != " " and text[i - 1] in " \n\t"):
                i += 1
            place = p, i
        else:
            place = (p + 1, 0) if p + 1 < len(d) else (p, i)
        self.go(place, select)

    def tab(self, back):
        first, last = self.chosen()
        paragraph = self.document.paragraphs[first]
        if back or last - first > 1 or paragraph.kind and not self.selection() and self.cursor[1] == 0:
            self.shape(lambda p: p.but(level=max(0, min(p.level + (-1 if back else 1), MAX_LEVEL))))
        else:
            self.type_text("\t")

    # ---- drawing ----
    def size(self):
        width, height = self.w.size()
        return width, max(height - TOP - BOTTOM, 40)

    def left(self):
        """Where the paper begins: in the middle, or so that the text can be seen."""
        width, page = self.size()[0], self.document.page
        if width >= page[0] + 16:
            return (width - page[0]) // 2
        return min(max(width - page[0] - 8, 12 - page[2]), 8)

    def draw(self, follow=True):
        document = self.document
        height = self.size()[1]
        x, y, line = document.place(*self.cursor)
        if follow:
            self.top = min(self.top, y - 12)
            if line.high < height - 40 or y > self.top + height - 40:   # else a picture that is larger than the window
                self.top = max(self.top, y + min(line.high, height - 60) + 24 - height)
        total = document.top(document.pages())
        self.top = max(0, min(self.top, total - height))
        left = self.left()
        cursor = f"{left + x} {y - self.top} {line.high}"
        self.time += 1
        text = document.draw(self.top, height, left, self.selection(), self.file_of)
        chosen = self.chosen_picture()
        if chosen:
            x, y, w, h = self.frame or document.picture_box(*chosen[:2])
            x, y = x + left, y - self.top
            if self.frame:
                text += "\n" + "\n".join(outline(x, y, w, h, 1))
            for a, b in ((x, y), (x + w, y), (x, y + h), (x + w, y + h)):
                text += f"\nfill {a - CORNER} {b - CORNER} {2 * CORNER} {2 * CORNER} #2F6FD0\nfill {a - CORNER + 1} {b - CORNER + 1} {2 * CORNER - 2} {2 * CORNER - 2} #FFFFFF"
        now = text, cursor, f"{self.top} {height} {total}"
        if now != self.drawn:
            change(self.sheet.folder, now[0], cursor=cursor, scroll=now[2])
            self.drawn = now
        self.drop_pictures(MAX_DRAWN)
        self.show_state()

    def show_state(self):
        look, paragraph = self.current(), self.document.paragraphs[self.cursor[0]]
        size = look[SIZE] / 2
        now = {"style": paragraph.style, "font": look[FONT][:15], "size": f"{size:g}", "color": name_of(COLORS, look[COLOR], "Color"),
               "align": name_of(ALIGNS, paragraph.align), "list": name_of(LISTS, paragraph.kind), "spacing": f"{paragraph.spacing / 100:g}"}
        for label, index in ("B", BOLD), ("I", ITALIC), ("U", UNDERLINE), ("S", STRIKE):
            now[label] = "#A9C8F5" if look[index] else None
        now["menu"] = PICTURE_MENU if self.chosen_picture() else MENU
        page = self.page_of_cursor()
        words = self.document.words()
        now["status"] = (f"Page {page + 1} of {self.document.pages()}   {words} word{'' if words == 1 else 's'}"
                         + ("   not saved" if self.changed else "") + (f"   {self.message}" if self.message else ""))
        now["title"] = ("* " if self.changed else "") + (os.path.basename(self.path) if self.path else "New document") + " - Writer", self.path
        for part, value in now.items():
            if self.shown.get(part, 0) == value:
                continue
            if part == "title":
                self.w.set(title=value[0], file=value[1])
            elif part == "menu":
                self.sheet.set(menu="|".join(value))
            elif len(part) == 1:
                self.w[part].set(background=value)
            elif part == "color":
                self.w[part].text = value
                self.w[part].set(color=look[COLOR] or None)
            else:
                self.w[part].text = value
        self.shown = now

    def page_of_cursor(self):
        return (self.document.place(*self.cursor)[1] - GAP) // (self.document.page[1] + GAP)

    # ---- the mouse ----
    def press(self, x, y):
        """Returns whether the cursor should be visible afterwards."""
        x0, y0 = x - self.left(), y + self.top
        chosen = self.chosen_picture()
        self.resizing = self.frame = None
        if chosen:
            left, top, w, h = self.document.picture_box(*chosen[:2])
            for right in 0, w:
                for bottom in 0, h:
                    if abs(x0 - left - right) <= CORNER + 2 and abs(y0 - top - bottom) <= CORNER + 2:
                        self.resizing = left + w - right, top + h - bottom
                        return False
        hit = self.document.picture_at(x0, y0)
        if hit:
            self.want, self.last_press = None, (0, None, 0)
            self.go((hit[0], hit[1] + 1))
            self.anchor = hit
            return False
        place = self.document.at(x - self.left(), y + self.top)
        now, (then, before, count) = time.ticks_ms(), self.last_press
        count = count + 1 if before == place and time.ticks_diff(now, then) < 500 else 1
        self.last_press = now, place, count
        self.want = None
        self.go(place)
        p, i = place
        text = self.document.paragraphs[p].text
        if count == 2:                              # the word
            a = b = i
            while a and (text[a - 1].isalpha() or text[a - 1].isdigit()):
                a -= 1
            while b < len(text) and (text[b].isalpha() or text[b].isdigit()):
                b += 1
            self.anchor, self.cursor = (p, a), (p, b)
        elif count == 3:                            # the paragraph
            self.anchor, self.cursor = (p, 0), (p, len(text))
        return True

    def drag(self, x, y):
        chosen = self.resizing and self.chosen_picture()
        if chosen:                                  # it keeps its shape
            x0, y0, (left, top), picture = x - self.left(), y + self.top, self.resizing, chosen[2]
            share = max(abs(x0 - left) / picture.width, abs(y0 - top) / picture.height, 16 / min(picture.width, picture.height))
            new = Picture(None, "", picture.width * share, picture.height * share).fitting(*self.room())
            self.frame = left if x0 >= left else left - new.width, top if y0 >= top else top - new.height, new.width, new.height
            return False
        if self.last_press[2] == 1:
            place = self.document.at(x - self.left(), y + self.top)
            if place != self.cursor:
                self.go(place, True)
        return True

    def release(self):
        frame, self.resizing, self.frame = self.frame, None, None
        if frame and self.chosen_picture():
            self.resize_picture(*frame[2:])

    # ---- keys and buttons ----
    def key(self, k):
        base = k & ~(SHIFT | CTRL)
        if k >= planpi.SPECIAL and base in (UP, DOWN, LEFT, RIGHT, HOME, END, PAGE_UP, PAGE_DOWN):
            self.move(base, bool(k & SHIFT), bool(k & CTRL))
        elif base == DELETE:
            self.erase(False, bool(k & CTRL))
        elif k in self.keys:
            self.keys[k](self)
        elif 32 <= k < planpi.SPECIAL and not 127 <= k < 160:
            self.type_char(chr(k))

    def select_all(self):
        d = self.document.paragraphs
        self.anchor, self.cursor, self.look = (0, 0), (len(d) - 1, len(d[-1].text)), None

    actions = {
        "New": new, "Open": open, "Save": save, "Save as": lambda self: self.save(True), "Undo": lambda self: self.again(True), "Redo": lambda self: self.again(False),
        "Find": find, "Replace": replace, "Page break": page_break, "Picture": insert_picture, "Quarter of the page": lambda self: self.share_of_page(0.25),
        "Half of the page": lambda self: self.share_of_page(0.5), "All of the page": lambda self: self.share_of_page(1), "Original size": lambda self: self.share_of_page(None),
        "Page break here": page_break, "Cut": cut, "Copy": copy, "Paste": paste, "Select all": select_all,
        "B": lambda self: self.toggle("bold", BOLD), "I": lambda self: self.toggle("italic", ITALIC),
        "U": lambda self: self.toggle("underline", UNDERLINE), "S": lambda self: self.toggle("strike", STRIKE),
    }
    keys = {
        letter("n"): new, letter("o"): open, letter("s"): save, letter("z"): actions["Undo"], letter("y"): actions["Redo"], letter("f"): find,
        letter("x"): cut, letter("c"): copy, letter("v"): paste, letter("a"): select_all, letter("b"): actions["B"], letter("u"): actions["U"],
        CTRL | ord("i"): actions["I"], CTRL | ord("h"): replace, F1 + 2: lambda self: self.find(False),
        letter("l"): lambda self: self.shape(lambda p: p.but(align="left")), letter("e"): lambda self: self.shape(lambda p: p.but(align="center")),
        letter("r"): lambda self: self.shape(lambda p: p.but(align="right")), CTRL | ord("j"): lambda self: self.shape(lambda p: p.but(align="justify")),
        10: enter, 13: enter, 8: lambda self: self.erase(True), 9: lambda self: self.tab(False), 9 | SHIFT: lambda self: self.tab(True),
    }

    def choose(self, name, n):
        """Something in a button's menu."""
        if name == "text":
            menu = self.shown["menu"]
            if n < len(menu):
                self.actions[menu[n]](self)
        elif name == "style":
            self.set_style(list(STYLES)[n])
        elif name == "font":
            self.set_look(font=FONTS[n])
        elif name == "size":
            self.set_look(size=SIZES[n] * 2)
        elif name == "color":
            self.set_look(color=list(COLORS.values())[n])
        elif name == "align":
            self.shape(lambda p: p.but(align=list(ALIGNS.values())[n]))
        elif name == "list":
            self.shape(lambda p: p.but(kind=list(LISTS.values())[n]))
        elif name == "spacing":
            self.shape(lambda p: p.but(spacing=list(SPACINGS.values())[n]))

    def event(self, e):
        """Returns whether the cursor should be visible afterwards."""
        if e.kind in ("key", "click", "menu", "press"):
            self.message = ""
        if e.kind == "key":
            self.key(e.values[0])
        elif e.kind == "click":
            self.typing = False
            self.actions[e.name](self)
        elif e.kind == "menu":
            self.typing = False
            self.choose(e.name, e.values[0])
        elif e.kind == "press":
            return self.press(*e.values)
        elif e.kind == "drag":
            return self.drag(*e.values)
        elif e.kind == "release":
            self.release()
            return False
        elif e.kind == "wheel":
            self.top += e.values[0] * 60
            return False
        else:
            return False
        return True

    def run(self):
        while True:
            seen = planpi.changes(self.w.folder)
            if not seen:
                return                              # somebody deleted the window
            events = self.w.poll()
            follow = False
            for e in events:                        # all of them, and then draw once
                if e.kind == "close":
                    if self.may_leave():
                        self.w.close()
                        return
                    continue
                try:
                    follow = self.event(e) or follow and e.kind != "wheel"
                except MemoryError:
                    self.message = "Out of memory: that change is too large"
            if events:
                self.draw(follow)
            else:
                planpi.wait_change(self.w.folder, seen)


if __name__ == "__main__":
    if "--help" in sys.argv:
        sys.exit(print(__doc__))
    Writer(os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else None).run()
