"""Documents for /apps/writer.py: paragraphs, how they look, and where each line goes on the pages.

A Look is a tuple (font, half points, bold, italic, underline, strike, color); color "" is the usual one.
A picture is a character of the text, HOLDER, with a Picture as the last item of its look.
Paragraphs never change: editing puts new ones in their place, which makes undo simple.
Places are (paragraph, character). Positions are pixels, 96 to the inch."""
from bisect import bisect_right

import fonts

FONT, SIZE, BOLD, ITALIC, UNDERLINE, STRIKE, COLOR, PICTURE = range(8)
HOLDER = "\ufffc"
PLAIN = "Arial", 22, False, False, False, False, ""
BLUE = "#1F4E9E"
# Style: how its text looks, and the space before and after, in pixels
STYLES = {"Normal": (PLAIN, 0, 10), "Title": (("Arial", 52, True, False, False, False, ""), 0, 16),
          "Heading 1": (("Arial", 36, True, False, False, False, BLUE), 20, 8), "Heading 2": (("Arial", 28, True, False, False, False, BLUE), 14, 6),
          "Heading 3": (("Arial", 24, True, False, False, False, BLUE), 12, 4)}
A4 = 794, 1123, 96, 96, 96, 96                      # width, height; margins left, top, right, bottom
TAB, INDENT, MAX_LEVEL, GAP = 48, 28, 8, 16         # GAP: between pages
_shown = {}


class Picture:
    """data: the file; kind: how its name ends, such as png; the size on the page, in pixels. It never changes."""
    __slots__ = "data", "kind", "width", "height", "about"

    def __init__(self, data, kind, width, height, about=""):
        self.data, self.kind, self.about = data, kind, about
        self.width, self.height = max(1, min(int(width), 4000)), max(1, min(int(height), 4000))

    def sized(self, width, height):
        return Picture(self.data, self.kind, width, height, self.about)

    def fitting(self, width, height):
        """This one, or a smaller one that has room there."""
        share = min(width / self.width, height / self.height)
        return self if share >= 1 else self.sized(self.width * share, self.height * share)


def shown(look):
    """(font, name of the font, size, color) for drawing."""
    out = _shown.get(look)
    if out is None:
        name = fonts.like(look[FONT]) + ("-bold" if look[BOLD] else "") + ("-italic" if look[ITALIC] else "")
        out = _shown[look] = fonts.get(name), name, max(10, min(round(look[SIZE] * 20 / 3), 5000)), look[COLOR] or "#000000"
    return out


def changed(look, **what):
    look = list(look)
    for name, value in what.items():
        look[("font", "size", "bold", "italic", "underline", "strike", "color").index(name)] = value
    return tuple(look)


def joined(runs):
    """Without empty runs, and with equal neighbours as one."""
    out = []
    for count, look in runs:
        if count and out and out[-1][1] == look:
            out[-1] = out[-1][0] + count, look
        elif count:
            out.append((count, look))
    return out


def outline(x, y, w, h, thick=2):
    return [f"fill {x} {y} {w} {thick} #2F6FD0", f"fill {x} {y + h - thick} {w} {thick} #2F6FD0",
            f"fill {x} {y} {thick} {h} #2F6FD0", f"fill {x + w - thick} {y} {thick} {h} #2F6FD0"]


class Line:
    """Characters start to end of a paragraph. stretch: pixels to add between its words, of which there are so many."""
    __slots__ = "start", "end", "x", "up", "high", "stretch", "gaps", "steps"


class Paragraph:
    """runs: [(how many characters, look)]. mark: the look of what is typed when it is empty. kind: "", bullet or number."""
    __slots__ = "text", "runs", "mark", "style", "align", "kind", "level", "spacing", "new_page", "lines", "width", "words"

    def __init__(self, text="", runs=None, mark=PLAIN, style="Normal", align="left", kind="", level=0, spacing=115, new_page=False):
        self.text, self.runs = text, joined(runs if runs is not None else [(len(text), mark)])
        self.mark = (self.runs[-1][1] if self.runs else mark)[:PICTURE]
        self.style, self.align, self.kind, self.level, self.spacing, self.new_page = style, align, kind, level, spacing, new_page
        self.lines = self.width = self.words = None

    def like(self, text, runs, mark=None, **what):
        """A paragraph with this text and the other properties of this one."""
        given = {n: getattr(self, n) for n in ("style", "align", "kind", "level", "spacing", "new_page")}
        given.update(what)
        return Paragraph(text, runs, mark or self.mark, **given)

    def but(self, **what):
        return self.like(self.text, self.runs, **what)

    def looks(self, a, b):
        """The runs of characters a to b."""
        out, at = [], 0
        for count, look in self.runs:
            n = min(at + count, b) - max(at, a)
            if n > 0:
                out.append((n, look))
            at += count
        return out

    def look_at(self, i):
        """The look of what would be typed at i: that of the character before it."""
        at = 0
        for count, look in self.runs:
            at += count
            if i <= at:
                return look[:PICTURE]
        return self.mark

    def picture(self, i):
        """The picture that character i is, or None."""
        if self.text[i:i + 1] == HOLDER:
            look = self.looks(i, i + 1)[0][1]
            return look[PICTURE] if len(look) > PICTURE else None
        return None

    def part(self, a, b):
        return self.like(self.text[a:b], self.looks(a, b), self.look_at(a if a else 1), new_page=self.new_page and a == 0)

    def plus(self, other):
        return self.like(self.text + other.text, self.runs + other.runs, self.mark if self.text or not other.text else other.mark)

    def looking(self, a, b, how):
        """With how(look) for the characters a to b."""
        return self.like(self.text, self.looks(0, a) + [(n, how(look)) for n, look in self.looks(a, b)] + self.looks(b, len(self.text)),
                         how(self.mark) if not self.text else None)

    def count_words(self):
        if self.words is None:
            self.words = len(self.text.replace(HOLDER, " ").split())
        return self.words

    # ---- lines ----
    def left(self):
        return (self.level + (1 if self.kind else 0)) * INDENT

    def lay_out(self, width):
        """Breaks the text into lines, once."""
        if self.width == width:
            return self.lines
        text, n = self.text, len(self.text)
        room = max(width - self.left(), 40)
        steps, heights, at = [0], [], 0             # where each character begins, if all were in one line
        for count, look in self.runs:
            if len(look) > PICTURE:
                for _ in range(count):
                    steps.append(steps[-1] + look[PICTURE].width)
                at += count
                heights.append((at, 0, 0, 0, look[PICTURE].height))
                continue
            font, _, size, _ = shown(look)
            base = steps.pop()
            steps += [base + x for x in font.widths(text[at:at + count], size)]
            at += count
            heights.append((at,) + font.height(size) + (0,))
        if not heights:
            font, _, size, _ = shown(self.mark)
            heights.append((0,) + font.height(size) + (0,))
        lines, start = [], 0
        while True:
            stop = text.find("\n", start)
            stop = n if stop < 0 else stop
            tab = text.find("\t", start, stop)
            if tab >= 0:
                steps = steps[:]                    # tabs go to the next multiple of TAB in this line
                while 0 <= tab < stop and steps[tab] - steps[start] < room:
                    here = steps[tab] - steps[start]
                    by = (here // TAB + 1) * TAB - here - (steps[tab + 1] - steps[tab])
                    steps[tab + 1:] = [x + by for x in steps[tab + 1:]]
                    tab = text.find("\t", tab + 1, stop)
            end = bisect_right(steps, steps[start] + room) - 1
            soft = end < stop
            if soft:                                # it doesn't fit: between words, if possible
                end = max(end, start)
                if text[end] != " " and (text[end] != HOLDER or end == start):
                    space = max(text.rfind(c, start, end) for c in HOLDER + " -\t\u2013\u2014/")
                    end = space + 1 if space >= start else max(end, start + 1)
                while end < stop and text[end] == " ":
                    end += 1
                soft = end < stop
            if not soft:
                end = min(stop + 1, n)
            line = Line()
            line.start, line.end, line.steps = start, end, steps
            before = -1
            tall = []
            for last, up, down, gap, high in heights:
                if last > start and before < end - 1 or before < 0 and last == 0:
                    tall.append((up, down + gap, high))
                before = last - 1
            tall = tall or [(heights[-1][1], heights[-1][2], 0)]
            up, down = max(t[0] for t in tall), max(t[1] for t in tall)
            more = (up + down) * self.spacing // 100 - up - down
            up = max(up, max(t[2] for t in tall))   # a picture stands where the letters stand
            line.high, line.up = up + down + more, up + more // 2
            last = end
            while last > start and text[last - 1] in " \n":
                last -= 1
            spare = room - (steps[last] - steps[start])
            line.gaps = text.count(" ", start, last) if soft and self.align == "justify" else 0
            line.stretch = max(spare, 0) if line.gaps else 0
            line.x = self.left() + (max(spare, 0) if self.align == "right" else max(spare, 0) // 2 if self.align == "center" else 0)
            lines.append(line)
            start = end
            if start >= n and not (n and text[n - 1] == "\n" and lines[-1].start < n):
                break
        self.lines, self.width = lines, width
        return lines

    def x_of(self, line, i):
        x = line.x + line.steps[i] - line.steps[line.start]
        if line.stretch:
            x += line.stretch * min(self.text.count(" ", line.start, i), line.gaps) // line.gaps
        return x

    def character(self, line, x):
        """The place in a line that is nearest to x."""
        last = line.end
        if last > line.start and (last < len(self.text) or self.text[last - 1] == "\n"):
            last -= 1                               # what follows belongs to the next line
        best = line.start
        for i in range(line.start, last + 1):
            here = self.x_of(line, i)
            if here >= x:
                return i if i == line.start or here - x < x - self.x_of(line, i - 1) else i - 1
            best = i
        return best

    def line_of(self, i):
        for n, line in enumerate(self.lines):
            if i < line.end:
                return n
        return len(self.lines) - 1


class Document:
    def __init__(self, paragraphs=None, page=A4):
        self.paragraphs = paragraphs or [Paragraph()]
        self.page = page
        self.starts = []                            # (page, y) of each paragraph, inside the margins
        self.end = 0, 0
        self.flow(0, len(self.paragraphs))

    # ---- pages ----
    def width(self):
        return max(self.page[0] - self.page[2] - self.page[4], 100)

    def height(self):
        return max(self.page[1] - self.page[3] - self.page[5], 100)

    def walk(self, p):
        """Yields (line, page, y), and at the end (None, page, y) where the next paragraph starts."""
        paragraph = self.paragraphs[p]
        page, y = self.starts[p]
        lines, most = paragraph.lay_out(self.width()), self.height()
        _, before, after = STYLES[paragraph.style]
        if y or not page:
            y += before if p else 0
        # A title stays with what follows it.
        need = lines[0].high + (40 if paragraph.style.startswith("Heading") else 0)
        if y and (paragraph.new_page and p or y + need > most):
            page, y = page + 1, 0
        for line in lines:
            if y and y + line.high > most:
                page, y = page + 1, 0
            yield line, page, y
            y += line.high
        near = paragraph.kind and p + 1 < len(self.paragraphs) and self.paragraphs[p + 1].kind
        yield None, page, y + (2 if near else after)

    def flow(self, first, last):
        """Finds the places of the paragraphs again: first to last have changed, others may move."""
        starts, n = self.starts, len(self.paragraphs)
        at = starts[first] if first < len(starts) and first else (0, 0)
        for p in range(first, n):
            if p > last and p < len(starts) and starts[p] == at:
                return                              # from here on, all is as it was
            if p < len(starts):
                starts[p] = at
            else:
                starts.append(at)
            for line, page, y in self.walk(p):
                pass
            at = page, y
        del starts[n:]
        self.end = at

    def pages(self):
        return self.end[0] + (0 if self.end[1] == 0 and self.end[0] else 1)

    def replace(self, first, last, new):
        """Puts new paragraphs in the place of first to last (without last); returns the old ones."""
        old = self.paragraphs[first:last]
        self.paragraphs[first:last] = new
        if len(new) != last - first:
            keep = self.starts[first] if first < len(self.starts) else (0, 0)
            self.starts[first:last] = [keep] + [(-1, 0)] * (len(new) - 1)
        self.flow(max(first - 1, 0), first + len(new))      # the one before: the space after it may differ
        return old

    def top(self, page, y=None):
        """How far down a page is; with y, a place inside its margins."""
        return GAP + page * (self.page[1] + GAP) + (0 if y is None else self.page[3] + y)

    def place(self, p, i):
        """(x, y, line) of the cursor there; x from the edge of the paper."""
        paragraph = self.paragraphs[p]
        paragraph.lay_out(self.width())
        n = paragraph.line_of(i)
        for k, (line, page, y) in enumerate(self.walk(p)):
            if k == n:
                return self.page[2] + paragraph.x_of(line, i), self.top(page, y), line

    def find_line(self, y):
        """(paragraph, line) at y, or the nearest one above."""
        page = max(0, min((y - GAP) // (self.page[1] + GAP), self.pages() - 1))
        inner = y - self.top(page, 0)
        p = max(bisect_right(self.starts, (page, max(inner, 0))) - 1, 0)
        best = None
        while p < len(self.paragraphs):
            for line, at, top in self.walk(p):
                if line and best and (at, top) > (page, inner):
                    return best
                if line:
                    best = p, line
            p += 1
        return best

    def at(self, x, y):
        """The place in the text at x, y."""
        p, line = self.find_line(y)
        return p, self.paragraphs[p].character(line, x - self.page[2])

    def picture_box(self, p, i):
        """(x, y, width, height) of a picture in the text; x from the edge of the paper."""
        paragraph = self.paragraphs[p]
        for line, page, y in self.walk(p):
            if line and line.start <= i < line.end:
                picture = paragraph.picture(i)
                return self.page[2] + paragraph.x_of(line, i), self.top(page, y) + line.up - picture.height, picture.width, picture.height

    def picture_at(self, x, y):
        """The place (paragraph, character) of the picture at x, y, or None."""
        p, line = self.find_line(y)
        for i in range(line.start, line.end):
            if self.paragraphs[p].picture(i):
                left, top, width, height = self.picture_box(p, i)
                if left <= x < left + width and top <= y < top + height:
                    return p, i
        return None

    def label(self, p):
        """What stands before an item of a list."""
        paragraph = self.paragraphs[p]
        if paragraph.kind == "bullet":
            return "\u2022\u25cb\u25aa"[paragraph.level % 3]
        n = 1
        for q in range(p - 1, -1, -1):
            other = self.paragraphs[q]
            if not other.kind or other.level < paragraph.level or other.level == paragraph.level and other.kind != "number":
                break
            n += other.level == paragraph.level
        if paragraph.level % 3 == 1:
            return chr(97 + (n - 1) % 26) + "."
        return f"{n}."

    # ---- the text ----
    def between(self, a, b):
        """The paragraphs from place a to place b."""
        (p, i), (q, j) = a, b
        if p == q:
            return [self.paragraphs[p].part(i, j)]
        return [self.paragraphs[p].part(i, len(self.paragraphs[p].text))] + self.paragraphs[p + 1:q] + [self.paragraphs[q].part(0, j)]

    def find(self, what, place):
        """The next place of a text, from there on and then from the beginning; None if it isn't there."""
        what, n = what.lower(), len(self.paragraphs)
        for k in range(n + 1):
            p = (place[0] + k) % n
            i = self.paragraphs[p].text.lower().find(what, place[1] if k == 0 else 0)
            if i >= 0:
                return p, i
        return None

    def words(self):
        return sum(p.count_words() for p in self.paragraphs)

    # ---- drawing ----
    def draw(self, top, height, left, selection=None, files=None):
        """The lines of a drawing (see WINDOWS.md): what is from top on, that high. left: where the paper begins.
        files(picture): the path of a PPM file with it, or None if it can't be shown."""
        out, texts = [], []
        first = max(0, (top - GAP) // (self.page[1] + GAP))
        for page in range(first, self.pages()):
            y = self.top(page) - top
            if y > height:
                break
            out.append(f"fill {left + 3} {y + 3} {self.page[0]} {self.page[1]} #8C939E")
            out.append(f"fill {left} {y} {self.page[0]} {self.page[1]} #FFFFFF")
        left += self.page[2]
        p = max(bisect_right(self.starts, (first, max(0, top - self.top(first, 0)))) - 1, 0)
        while p < len(self.paragraphs):
            paragraph, number = self.paragraphs[p], 0
            for line, page, y in self.walk(p):
                if not line:
                    break
                y = self.top(page, y) - top
                if y > height:
                    return "\n".join(out + texts)
                if y + line.high > 0:
                    if selection and selection[0] <= (p, line.end) and (p, line.start) <= selection[1]:
                        self.draw_selection(out, p, line, left, y, selection)
                    self.draw_line(texts, paragraph, line, left, y + line.up, files)
                    if selection and HOLDER in paragraph.text:
                        self.draw_frames(texts, p, line, left, y + line.up, selection)
                    if not number and paragraph.kind:
                        look = (paragraph.runs[0][1] if paragraph.runs else paragraph.mark)[:PICTURE]
                        _, _, size, ink = shown(look)
                        texts.append(f"text {left + line.x - 20} {y + line.up} {size} {fonts.like(look[FONT])} {ink} {self.label(p)}")
                number += 1
            p += 1
        return "\n".join(out + texts)

    def draw_selection(self, out, p, line, left, y, selection):
        (p0, i0), (p1, i1) = selection
        paragraph = self.paragraphs[p]
        a = max(line.start, i0) if p == p0 else line.start
        b = min(line.end, i1) if p == p1 else line.end
        x0, x1 = paragraph.x_of(line, a), paragraph.x_of(line, b)
        if p < p1 and line.end == len(paragraph.text):
            x1 += 7                                 # the end of the paragraph
        if x1 > x0 and a <= b:
            out.append(f"fill {left + x0} {y} {x1 - x0} {line.high} #BBD6FB")

    def draw_frames(self, out, p, line, left, base, selection):
        """Around the pictures that are selected."""
        paragraph = self.paragraphs[p]
        for i in range(line.start, line.end):
            picture = selection[0] <= (p, i) < selection[1] and paragraph.picture(i)
            if picture:
                out += outline(left + paragraph.x_of(line, i), base - picture.height, picture.width, picture.height)

    def draw_line(self, out, paragraph, line, left, base, files):
        text, at = paragraph.text, 0
        for count, look in paragraph.runs:
            a, b = max(at, line.start), min(at + count, line.end)
            at += count
            if a >= b:
                continue
            if len(look) > PICTURE:
                picture = look[PICTURE]
                w, h = picture.width, picture.height
                path = files and files(picture)
                for i in range(a, b):
                    x = left + paragraph.x_of(line, i)
                    if path:
                        out.append(f"picture {x} {base - h} {w} {h} {path}")
                    else:
                        out.append(f"fill {x} {base - h} {w} {h} #D8DCE2")
                        if w > 90 and h > 20:
                            out.append(f"text {x + 8} {base - h + 18} 130 sans #606870 {picture.kind.upper()} picture")
                continue
            _, name, size, ink = shown(look)
            head = f"{base} {size} {name} {ink} "
            piece = text[a:b]
            if line.stretch or "\t" in piece or "\n" in piece:  # word by word
                i = a
                while i < b:
                    if text[i] in " \t\n":
                        i += 1
                        continue
                    end = i
                    while end < b and text[end] not in " \t\n":
                        end += 1
                    out.append(f"text {left + paragraph.x_of(line, i)} {head}{text[i:end]}")
                    i = end
            else:
                out.append(f"text {left + paragraph.x_of(line, a)} {head}{piece}")
            if look[UNDERLINE] or look[STRIKE]:
                if b == line.end:
                    while b > a and text[b - 1] in " \n":
                        b -= 1
                x, thick = left + paragraph.x_of(line, a), max(1, size // 160)
                wide = left + paragraph.x_of(line, b) - x
                if look[UNDERLINE]:
                    out.append(f"fill {x} {base + 1 + size // 120} {wide} {thick} {ink}")
                if look[STRIKE]:
                    out.append(f"fill {x} {base - size // 36} {wide} {thick} {ink}")
