"""One page in a part of a window: the whole one in the browser, or one in an <iframe> of another (frame.py).

_web (src/python/modweb.c) reads and places a page; here is what is around that: its styles and pictures, its
fields, links and forms. All that there is only once belongs to the browser, self.b: the window, the connections,
what is kept in memory. A page inside of another is a part inside of its part: page/frame12, with fields of its own."""
import os
import re
import time
from html import escape
from urllib.parse import unquote, urldefrag, urlencode, urljoin, urlsplit

import _image
import _web
import planpi
import web.scripts
from web.fetch import Problem, Stopped
from web.html import to_utf8
from window import Window, dialog

IMAGE_MENU = "Copy image|Download image|Open image in browser"
KINDS = "image/webp,image/png,image/jpeg,image/svg+xml,image/gif;q=0.9"
AT_ONCE = 8                                         # what is on its way
PATIENCE = 2500                                     # ms: then a page is shown without the styles that are still missing
MAX_SHEETS, MAX_SHEET, MAX_STYLES = 60, 2 << 20, 4 << 20   # style sheets: how many, bytes in one, in all
MAX_PICTURES, MAX_PIXELS, MAX_FIELDS = 150, 4 << 20, 250
LOOK = """<style>body{font-family:sans-serif;margin:24px 40px;color:#202428}h1{font-size:28px}h2{font-size:18px;margin-top:24px}
a{color:#1a4fc0;text-decoration:none}li{margin:5px 0}small{color:#707884}</style>"""


def clean_name(name):
    """A name for a file, whatever a server says."""
    return "".join(c for c in name.replace("\\", "/").rpartition("/")[2] if c.isalpha() or c.isdigit() or c in " ._-()").strip(" .")[-60:]


def inside_address(source):
    """The data of a data: address."""
    head, _, data = source.partition(",")
    try:
        if head.endswith(";base64"):
            from base64 import b64decode
            return b64decode("".join(unquote(data).split()))
        return unquote(data).encode()
    except ValueError:
        return b""


class View:
    most_pixels = MAX_PIXELS                        # of the pictures in its part of the window

    def __init__(self, browser, key, part, name, parent=None):
        self.b, self.ident, self.part, self.name, self.parent = browser, key, part, name, parent     # ident: what scripts know it by; name: of its part
        self.frames = {}                            # node: the web.frame.Frame in that <iframe>
        self.scripts = None                         # web.scripts.Scripts of this page, if its site is trusted
        self.web = self.answer = None               # _web.Page; what the server sent
        self.shown = False                          # whether it has its place in the window
        self.url = self.base = self.origin = ""
        self.secure = False                         # it is encrypted, or in one that is: then all that belongs to it is, too
        self.serial = 0
        self.jump_to = "0 0"
        self.fields = {}                            # node: where its part of the window is
        self.files = {}                             # name: pixels, of the pictures in the window
        self.bad = set()                            # those that can't be drawn
        self.chosen = -1                            # the node that Tab went to
        self.top = self.height = 0
        self.size = 0, 0
        self.only_picture = False                   # the page is just a picture
        self.automatic = 0                          # how often its scripts have opened another page, since the user did something
        self.site = self.called = self.real = ""    # of one inside of another: see web/frame.py
        self.want = None
        self.usual = None                           # where its links go, if they don't say
        self.clear()

    def clear(self):
        self.acted = 0                              # when the user last did something on it
        self.tried, self.near, self.numbers, self.budget, self.sheets = set(), set(), {}, MAX_STYLES, 0
        self.restyle = self.relayout = self.redraw = self.later = False    # later: pictures are there that write() hasn't named
        self.hidden = False                         # its styles hide everything, until JavaScript would show it

    def lately(self):
        """Whether the user has just done something on this page."""
        return self.acted and time.ticks_diff(time.ticks_ms(), self.acted) < 5000

    def everyone(self):
        """This page and all inside of it."""
        yield self
        for f in list(self.frames.values()):
            yield from f.everyone()

    def close_page(self):
        """Makes room."""
        self.shown = False
        for f in list(self.frames.values()):
            f.close()
        self.frames = {}
        if self.scripts:
            self.scripts.stop()
        self.scripts = None
        self.b.forget(self)
        if self.web:
            self.web.close()
        self.web = None

    def read_page(self, data, styles, scripts):
        """What comes instead of it; url, base and origin are there already."""
        self.styled = styles
        self.clear()
        head = data[:8192].lower()
        found = re.search(rb"<base[^>]* target *= *[\"']?([a-z0-9_-]+)", head) if b"<base" in head else None
        self.usual = found.group(1).decode() if found else None
        self.web = _web.Page(data, self.b.fonts, self.b.check, scripts, self is not self.b)
        if scripts:
            self.scripts = web.scripts.Scripts(self)
        base = self.web.info()[1]
        self.base = urljoin(self.base, base) if base else self.base

    # ---- the pages inside of it ----
    def frame_for(self, node):
        """The one in this <iframe>, a new one if need be; None: that would be too many."""
        frame = self.frames.get(node)
        if not frame:
            from web.frame import Frame, MAX_FRAMES
            if sum(1 for _ in self.b.everyone()) > MAX_FRAMES or node < 0:
                return None
            frame = self.frames[node] = Frame(self, node)
        return frame

    def place_frames(self):
        """After each layout: where they are now, and which have come or gone."""
        there = self.web.frames()
        for number, (node, *box) in enumerate(there):
            frame = self.frame_for(node)
            if frame:
                frame.number = number
                frame.place(*box)
        nodes = {f[0] for f in there}
        for node in [n for n in self.frames if n not in nodes]:
            self.frames.pop(node).close()

    def turn_frames(self):
        """Goes on with all of them for a moment. Whether there is more to do at once."""
        more = False
        for frame in list(self.frames.values()):
            more |= frame.turn()
        return more

    def meant(self, target):
        """The view that a link or form with this target goes to. None: this page may not do that."""
        target = target or self.usual or "_self"
        low = target.lower()
        if low == "_self":
            return self
        if low in ("_top", "_blank", "_new", "_parent"):
            view = (self.parent or self) if low == "_parent" else self.b
        else:
            view = next((v for v in self.b.everyone() if v is not self.b and v.called == target), self.b)
        if not self.may_move(view, low in ("_top", "_parent")):
            self.b.status("The page around this one doesn't allow it to do that")
            return None
        return view

    def may_move(self, view, out=True):
        """Whether this page may open another one in that view. In itself and all inside of it: yes. The whole window: if the user
        has just clicked here, or it is of the same site. Others: only of the same site. An <iframe> may forbid all that: sandbox."""
        up = view
        while up:
            if up is self:
                return True
            up = up.parent
        words, kin = self.sandbox if self is not self.b else None, False
        up = view
        while up:                                   # what is inside of a page of the same site belongs to it, too
            kin, up = kin or up.origin == self.origin != "null", up.parent
        if view is not self.b:
            return kin and words is None
        if words is not None and not words & ({"allow-top-navigation", "allow-top-navigation-by-user-activation"} if out else {"allow-popups"}):
            return False
        return kin or bool(self.lately())

    def across(self, url):
        """Whether an address is of another site than the whole page: such pages get only the cookies that are meant for that."""
        return False

    # ---- its place in the window ----
    def lay_out(self):
        """Without being interrupted, for then the page could not be used."""
        begun = time.ticks_ms()
        was, self.b.quiet = self.b.quiet, self.b.quiet or self.shown or self is not self.b
        try:
            self.size = self.inside()
            self.height = self.web.layout(*self.size, not self.styled or self.hidden, self.answer is not None and not self.b.images and not self.only_picture)
        finally:
            self.b.quiet = was
        self.restyle = self.relayout = False
        self.took = time.ticks_diff(time.ticks_ms(), begun)

    def amount(self):
        """How much there is to see on the page."""
        return sum(len(line) - 20 for line in self.web.drawing().split("\n") if line.startswith("text ")) + 40 * len(self.web.fields()) + 40 * len(self.web.pictures(0, 1 << 26)) + 40 * sum(f[3] > 0 for f in self.web.frames())

    def first_show(self):
        """Lays it out for the first time, and takes away what was in its part of the window."""
        self.lay_out()
        if self.styled and self.answer and not self.scripts and self.amount() < 60:
            seen, self.hidden = self.amount(), True
            self.lay_out()
            if self.amount() < 2 * seen + 20:
                self.hidden = False
                self.lay_out()
        self.empty()
        self.shown = True

    def empty(self):
        """Its part of the window, without all that is in there."""
        for name in self.files:
            self.remove_file(name)
        for node in self.fields:
            try:
                self.part[f"field{node}"].remove()
            except KeyError:
                pass
        self.fields, self.files, self.bad, self.chosen = {}, {}, set(), -1

    def place_of(self, name):
        if not name:
            return 0
        y = self.web.find(name)
        return max(y if y >= 0 else self.web.find(unquote(name)), 0)

    def jump(self, top):
        self.serial += 1
        self.top = max(0, min(top, self.height - self.size[1]))
        self.jump_to = f"{self.top} {self.serial}"
        self.write()

    def write(self):
        """Everything on the page, for the desktop to draw."""
        self.redraw = self.later = False
        head = (f"kind: drawing\n{self.placing()}scrolls: yes\nlong: {self.height}\ntop: {self.jump_to}\n"
                f"background: #{self.web.background():06x}\ncopy: yes\npicture_menu: {IMAGE_MENU}\nbase: {' '.join(self.base.split())}\n\n")
        planpi.replace(self.part.folder + "/contents", None, head + self.web.drawing(self.chosen if self.chosen >= 0 else None))
        part, there = self.part, set()
        for node, x, y, w, h, kind in self.web.fields()[:MAX_FIELDS]:
            there.add(node)
            where = x, y, w, h
            name = f"field{node}"
            if node not in self.fields:
                text = self.scripts and self.scripts.values.get(node)
                if text is None:
                    text = self.web.text(node) if kind == "textarea" else (self.web.get(node, "value") or "")
                text = text if kind == "textarea" else text.replace("\n", " ")
                part.add("field", name, text, x=x, y=y, width=max(w, 20), height=max(h, 20), secret="yes" if kind == "password" else None)
            elif self.fields[node] != where:
                part[name].set(x=x, y=y, width=max(w, 20), height=max(h, 20))
            self.fields[node] = where
        for node in [n for n in self.fields if n not in there]:
            part[f"field{node}"].remove()
            del self.fields[node]
        self.place_frames()

    def read(self, answer, most=0):
        """Any kind of answer as HTML; most: only so many bytes of it."""
        kind = answer.kind
        self.only_picture = kind.startswith("image/")
        if kind in ("text/html", "application/xhtml+xml"):
            return bytes(to_utf8(answer.data[:most] if most else answer.data, answer.charset))
        if self.only_picture:
            self.b.kept.put(answer.url, answer.data)
            return f'<title>{escape(self.file_name(answer))}</title><p><img src="{escape(answer.url)}" alt="a picture of a kind that can\'t be shown: {escape(kind)}">'.encode()
        if kind.startswith("text/") or kind in ("application/json", "application/xml", "application/javascript"):
            data = bytes(to_utf8(answer.data[:most or 1 << 20], answer.charset))
            return b"<pre>\n" + data.replace(b"&", b"&amp;").replace(b"<", b"&lt;") + b"</pre>"
        name = escape(self.file_name(answer))
        return (f"{LOOK}<h2>{name}</h2><p>This is a file ({escape(kind)}, {len(answer.data)} bytes{', only the beginning' if answer.cut else ''}), "
                f"not a page.<p>The button <b>Save</b> asks where to put it.").encode()

    def file_name(self, answer):
        name = unquote(urlsplit(answer.url).path.rpartition("/")[2])
        head = answer.headers.get("Content-Disposition", "")
        if "filename=" in head:
            name = head.partition("filename=")[2].split(";")[0].strip("\"' ")
        name = clean_name(name) or "page"
        if answer.kind == "text/html" and "." not in name:
            name += ".html"
        return name

    # ---- styles and pictures ----
    def ask(self, what, number, url, accept, *more):
        try:
            new = not self.b.fetcher.is_open(url)
            self.b.opened += new
            self.b.flying.append((what, number, url, self.b.fetcher.ask(url, accept, *more), time.ticks_ms(), self))
            return True
        except (Problem, OSError, ValueError, MemoryError):
            return False

    def whole_address(self, address):
        url = address if address[:5] in ("data:", "blob:") else urljoin(self.base, address.strip())
        return "https:" + url[5:] if self.secure and url[:5] == "http:" else url

    def at_hand(self, url):
        """The data of a picture or style sheet that needn't be got; or None."""
        if url[:5] == "blob:":
            return self.scripts and self.scripts.on_blobdata(url) or b""
        return inside_address(url) if url[:5] == "data:" else self.b.kept.get(url)

    def ask_styles(self):
        """Whether styles are missing that may still come."""
        if not self.styled or not self.answer:
            return False
        flying = {n for what, n, *_, view in self.b.flying if what == "sheet" and view is self}
        again, left = True, False
        while again:                                # one sheet can ask for others
            again = False
            for number, address in self.web.sheets(*self.inside()):
                if number in flying:
                    continue
                url = self.whole_address(address)
                data = self.at_hand(url)
                if data is None and self.sheets < MAX_SHEETS and self.budget > 0:
                    if self.b.busy(url):
                        left = True
                        continue
                    self.sheets += 1
                    if not self.shown and self is self.b:
                        self.b.status("Getting the styles of the page...")
                    if self.ask("sheet", number, url, "text/css,*/*;q=0.1"):
                        flying.add(number)
                        continue
                self.add_sheet(number, data)
                again = True
        return bool(flying) or left

    def add_sheet(self, number, data):
        if data is not None:
            data = bytes(data[:max(self.budget, 0)])
            self.budget -= len(data)
            self.restyle = True
        node = self.web.sheet(number, data)
        if self.scripts and node is not None and node >= 0:
            self.scripts.call("loaded", node, data is not None)

    def ask_pictures(self):
        """Whether there are more to ask for."""
        if not self.b.images and not self.only_picture or not self.answer:
            return False
        high, left = self.size[1], False
        for turn in range(3):                       # those that can be seen, those that move others, those near
            if left:
                break                               # first things first
            for number, address, node, width, _ in self.web.unsized() if turn == 1 else self.web.pictures(self.top - high * (turn // 2), self.top + high * (1 + turn // 2)):
                if number in self.tried:
                    continue
                if len(self.b.flying) >= AT_ONCE:
                    return True
                if turn == 1 and len(self.tried) > MAX_PICTURES:
                    break
                url = self.numbers.get(number)
                if not url:
                    url = self.numbers[number] = self.variant(address, node, width)
                data = self.at_hand(url)
                if data is None and self.b.busy(url):
                    left = True                     # others may come from elsewhere
                    continue
                self.tried.add(number)
                if turn != 1:
                    self.near.add(number)
                if data is not None:
                    self.add_picture(number, url, data)
                elif not self.ask("picture", number, self.asked_address(url), KINDS):
                    self.add_picture(number, url, None)
        return left

    def asked_address(self, url):
        return url + "?original" if urlsplit(url).hostname in self.b.original and "?" not in url else url

    def variant(self, address, node, width):
        """The address to get a picture from: the smallest one in srcset that is large enough."""
        source = self.whole_address(address)
        words = self.web.get(node, "srcset") if node >= 0 and width else None
        there, url = [], None
        for word in (words or "").split():          # address 320w, address 640w,address 800w
            if url is None:
                url = word.lstrip(",") or None
                continue
            wide, _, rest = word.partition(",")
            if wide[-1:] == "w" and wide[:-1].isdigit() and len(wide) < 7 and not url.startswith("data:"):
                there.append((int(wide[:-1]), self.whole_address(url)))
            url = rest or None
        there.sort()
        own = next((w for w, url in there if url == source), 0)
        best = next((v for v in there if v[0] >= width), None)
        return best[1] if best and (not own or best[0] < own) else source

    def get(self, url, connection, what):
        try:
            if what == "sheet":
                answer = self.b.fetcher.get(url, limit=MAX_SHEET, accept="text/css,*/*;q=0.1", page=False, asked=connection)
                return answer.data if answer.status == 200 and answer.kind in ("text/css", "text/plain") else None
            answer = self.b.fetcher.get(url, limit=6 << 20, accept=KINDS, page=False, asked=connection)
            return answer.data if answer.status == 200 and not answer.cut else None
        except (Problem, OSError, ValueError, MemoryError):
            return None
        except Stopped:
            raise
        except Exception:                           # HTTPException: without it, then
            return None

    def add_picture(self, number, url, data):
        size = _image.size(data) if data else None
        self.relayout |= self.web.picture(number, *(size[:2] if size else (0, 0)), bool(size) and size[2] == "svg shape")
        if size:
            self.later = True
            self.redraw |= number in self.near

    def draw_pictures(self):
        """Makes the files of the pictures near what can be seen."""
        high = self.size[1]
        for top, bottom in (self.top, self.top + high), (self.top - high // 2, self.top + 2 * high):
            for shot in self.web.shots(top, bottom):
                if shot[0] in self.files or shot[0] in self.bad:
                    continue
                if self.b.waiting or self.b.stop:
                    return
                if shot[2] * shot[3] + sum(self.files.values()) > self.most_pixels:
                    near = {s[0] for s in self.web.shots(self.top - high, self.top + 2 * high)}
                    for name in [n for n in self.files if n not in near]:
                        self.remove_file(name)
                        del self.files[name]
                    if shot[2] * shot[3] + sum(self.files.values()) > self.most_pixels:
                        return
                self.draw_picture(*shot)

    def draw_picture(self, name, number, w, h, whole_w, whole_h, x, y, back):
        self.bad.add(name)                          # until it is there
        folder = self.part.folder + "/"
        colors = ()
        try:
            if number < 0:
                data, *colors = self.web.svg(-number)
            else:
                url = self.numbers.get(number, "")
                data = self.at_hand(url)
                if data is None:                    # forgotten meanwhile
                    data = self.get(self.asked_address(url), None, "picture")
                    if data:
                        self.b.kept.put(url, data)
            picture = _image.ppm(data or b"", whole_w, whole_h, back, (x, y, w, h), *colors)
            if w * h <= 10000 and picture.endswith(bytes((back >> 16 & 255, back >> 8 & 255, back & 255)) * (w * h)):
                self.bad.discard(name)              # see-through: what is under it stays in sight, such as a box to tick
                self.files[name] = 0
                return
            with open(folder + ".new", "wb") as f:
                f.write(picture)
            os.rename(folder + ".new", folder + name)
        except (ValueError, MemoryError, OSError):
            return                                  # damaged, or no space
        self.bad.discard(name)
        self.files[name] = w * h
        now = time.ticks_ms()
        if time.ticks_diff(now, self.b.checked) >= 100:
            was, self.b.quiet = self.b.quiet, True
            self.b.check()
            self.b.quiet = was

    def remove_file(self, name):
        try:
            os.remove(f"{self.part.folder}/{name}")
        except OSError:
            pass

    # ---- what the user does ----
    def press(self, x, y):
        """A click on the page."""
        node, js = self.web.hit(x, y), self.active()
        if js:                                      # its scripts come first, and may be all there is to it
            js.user()
            self.leave_field()
            took = js.call("click", self.web.under(x, y), x, y)
            if not js.stopped:                      # if this was too much, it is a page without scripts from now on
                node = took
        if node is not None and node >= 0:
            self.activate(node)

    def act(self, node):
        """The same, but with a key."""
        js = self.active()
        if js:
            js.user()
            took = js.call("act", node)
            if not js.stopped:
                node = took
        if node is not None and node >= 0:
            self.activate(node)

    def leave(self):
        pass

    def runs(self):
        """Whether it has scripts that may run, also if they haven't begun."""
        return self.scripts is not None and not self.scripts.stopped

    def active(self):
        """The scripts of this page, if they still run."""
        return self.scripts if self.scripts and self.scripts.scripts is not None and not self.scripts.stopped else None

    def leave_field(self):
        js = self.active()
        if js and js.typed is not None:
            node, js.typed = js.typed, None
            js.call("left", node)

    def typed(self, node):
        """The user has changed a field."""
        js = self.active()
        if self.scripts and node in self.fields:
            text = self.part[f"field{node}"].text
            changed = text != self.scripts.values.get(node)
            self.scripts.values[node] = text
            if js and changed:
                js.user()
                js.typed = node
                js.call("typed", node, text)

    def enter(self, node):
        """Enter in a field."""
        form = self.web.form(node) if node in self.fields else -1
        buttons = [n for n in self.web.inputs(form) if self.web.tag(n) != "select" and (self.web.get(n, "type") or ("submit" if self.web.tag(n) == "button" else "")).lower() == "submit"] if form >= 0 else []
        js = self.active()
        if js:
            js.user()
            self.leave_field()
            if js.call("enter", node) is False:
                return
            if buttons:                             # Enter is a click on it
                self.act(buttons[0])
                return
            if form >= 0 and not js.call("submit", form, -1) and not js.stopped:
                return
        self.send(form, buttons[0] if buttons else None)

    def key(self, k):
        """A key for the scripts of the page. Whether it is still for the browser."""
        js = self.active()
        if not js:
            return True
        js.user()
        plain, mods = k & ~(planpi.SHIFT | planpi.CTRL | planpi.ALT), (1 if k & planpi.SHIFT else 0) | (2 if k & planpi.CTRL else 0) | (4 if k & planpi.ALT else 0)
        code = {10: 13, 27: 27, 9: 9, 8: 8, planpi.UP: 38, planpi.DOWN: 40, planpi.LEFT: 37, planpi.RIGHT: 39, planpi.HOME: 36, planpi.END: 35, planpi.PAGE_UP: 33, planpi.PAGE_DOWN: 34, planpi.DELETE: 46}.get(plain)
        if code:
            return js.call("key", code, "", mods) is not False
        if 32 <= plain < 0x110000 and plain < planpi.SPECIAL:
            c = chr(plain)
            return js.call("key", ord(c.upper()) if ord(c) < 128 and c.isalpha() or c.isdigit() or c == " " else 0, c, mods) is not False
        return True

    def do(self, what, *a):
        """Something that a script wanted."""
        if what in ("go", "reload", "back", "send"):
            self.automatic += 1
            if self.automatic > 8:
                self.b.status("This page wants to open others all the time: stopped")
                return
        if what == "go":
            url, replace = a
            if "#" in url and url.partition("#")[0] == urldefrag(self.url)[0]:
                self.follow(url)
            elif urlsplit(url).scheme not in ("http", "https"):
                self.b.status(f"Not opened: {url[:150]}")
            else:
                self.go_on(url, replace)
        elif what == "reload":
            self.again()
        elif what == "back":
            self.b.move(a[0])
        elif what == "send":
            self.send(*a)
        elif what == "fill":                        # a script writes the page of an <iframe>
            frame = self.frames.get(a[0])
            if frame:
                frame.fill(a[1])
        elif what == "came":                        # what is in an <iframe> is there
            if self.active():
                self.scripts.call("loaded", a[0], True)
        elif what == "act":
            self.activate(a[0])
        elif what == "focus":
            if a[0] in self.fields:
                self.b.w.set(focus=f"{self.name}/field{a[0]}")
        elif what == "scroll":
            self.jump(a[0])
            if self.scripts:
                self.scripts.call("scrolled", self.top)

    def activate(self, node):
        """A click on something, or Enter."""
        web, tag = self.web, self.web.tag(node)
        kind = (web.get(node, "type") or ("submit" if tag == "button" else "text")).lower()
        if tag in ("a", "area"):
            self.follow(web.get(node, "href"), web.get(node, "target"))
        elif tag == "summary":
            details = web.about(node)
            if details >= 0:
                web.on(details, not web.on(details))
                self.change_page()
        elif tag == "label":
            other = web.about(node)
            if other >= 0:
                self.activate(other)
        elif node in self.fields:
            self.b.w.set(focus=f"{self.name}/field{node}")
        elif tag == "select":
            self.choose_option(node)
        elif web.get(node, "disabled") is not None:
            pass
        elif kind in ("checkbox", "radio") and tag == "input":
            web.on(node, kind == "radio" or not web.on(node))
            self.write()
        elif kind == "reset":
            for other in web.inputs(web.form(node)) if web.form(node) >= 0 else ():
                if other in self.fields:
                    self.part[f"field{other}"].text = web.text(other) if web.tag(other) == "textarea" else web.get(other, "value") or ""
        elif kind in ("submit", "image"):
            self.send(web.form(node), node)

    def follow(self, to, target=None):
        to = to.strip()
        if to[:11].lower() == "javascript:":
            self.b.status("This link needs JavaScript" + ("" if self.scripts else ", which is off for this site"))
            return
        if self.url == "start":
            url = to
        elif to.startswith("#"):                    # also on a page that has no address of its own
            self.leave()
            self.show_fragment(urldefrag(self.url)[0] + to, to[1:])
            return
        else:
            url = urljoin(self.base, to)
        scheme = urlsplit(url).scheme
        if scheme not in ("http", "https"):
            self.b.status(f"Not opened: {url[:150]}")
            return
        page, _, fragment = url.partition("#")
        if "#" in url and page == urldefrag(self.url)[0] and self.meant(target) is self:       # somewhere on this page
            self.leave()
            self.show_fragment(url, fragment)
            return
        view = self.meant(target)
        if view:
            view.go(url)

    def choose_link(self, step):
        """Tab: the next link, from where the page is now."""
        order = self.web.links()
        if not order:
            return
        high = self.size[1]
        at = next((i for i, (node, _) in enumerate(order) if node == self.chosen), -1)
        if at < 0 or not self.top <= order[at][1] < self.top + high:
            ahead = [i for i, (_, y) in enumerate(order) if y >= self.top]
            at = (ahead[0] if step > 0 else ahead[0] - 1) if ahead else 0
        else:
            at += step
        self.chosen, y = order[at % len(order)]
        if not self.top <= y < self.top + high - 30:
            self.jump(y - high // 3)
        else:
            self.write()
        if self.chosen in self.fields:
            self.b.w.set(focus=f"{self.name}/field{self.chosen}")
        self.b.status(urljoin(self.base, self.web.get(self.chosen, "href") or "")[:150] if self.web.tag(self.chosen) == "a" else "")

    def change_page(self):
        """After something that moves things on it."""
        self.lay_out()
        self.top = max(0, min(self.top, self.height - self.size[1]))
        self.write()

    def lay_out_again(self):
        """After the look or the size has changed. Stays at about the same place."""
        share = self.top / max(self.height, 1)
        self.lay_out()
        self.jump(int(share * self.height))
        there = {shot[0] for shot in self.web.shots(0, 1 << 26)}
        for name in [n for n in self.files if n not in there]:
            self.remove_file(name)
            del self.files[name]

    # ---- forms ----
    def choose_option(self, node):
        options = [(n, " ".join(text.split()), chosen) for n, text, chosen, enabled in self.web.options(node) if enabled]
        if not options:
            return
        w = Window("Choose", width=360, height=min(len(options), 20) * 18 + 8, x=320, y=160)
        took = None
        try:
            chosen = next((str(i) for i, o in enumerate(options) if o[2]), "")
            w.add("list", "options", "\n".join(o[1] for o in options), x=0, y=0, width=0, height=0, selected=chosen)
            for event in w.events():
                if event.kind == "open" or event.kind == "key" and event.values[0] == 27:
                    took = event.values[0] if event.kind == "open" else None
                    break
        finally:
            w.close()
        if took is not None:
            self.web.on(options[took][0], True)
            if self.scripts:
                self.scripts.call("changed", node)
            self.change_page()

    def send(self, form, button=None):
        if form < 0:
            return
        web, values, secret = self.web, [], False
        for node in web.inputs(form):
            tag, name = web.tag(node), web.get(node, "name")
            kind = (web.get(node, "type") or ("submit" if tag == "button" else "text")).lower()
            secret |= tag == "input" and kind == "password"
            if not name or web.get(node, "disabled") is not None:
                continue
            value = web.get(node, "value")
            if tag == "select":
                values += [(name, " ".join(text.split()) if web.get(n, "value") is None else web.get(n, "value")) for n, text, chosen, _ in web.options(node) if chosen]
            elif tag == "textarea" or kind not in ("submit", "button", "reset", "image", "checkbox", "radio", "file"):
                text = self.scripts.values.get(node) if self.scripts and node not in self.fields else None
                if text is None:
                    text = self.part[f"field{node}"].text if node in self.fields else web.text(node) if tag == "textarea" else value or ""
                values.append((name, text.replace("\n", "\r\n") if tag == "textarea" else text))
            elif kind in ("checkbox", "radio"):
                if web.on(node):
                    values.append((name, "on" if value is None else value))
            elif node == button and kind == "submit":
                values.append((name, value or ""))
        action = (web.get(button, "formaction") if button is not None else None) or web.get(form, "action") or urldefrag(self.url)[0]
        url = urljoin(self.base, action.strip())
        if urlsplit(url).scheme not in ("http", "https"):
            self.b.status("This form does not go to a web server")
            return
        if secret and not url.startswith("https:"):
            if dialog("Browser", "This would send a password without encryption;\nothers on the way can read it.", ("Send anyway", "Cancel")) != "Send anyway":
                return
        view = self.meant((web.get(button, "formtarget") if button is not None else None) or web.get(form, "target"))
        if not view:
            return
        data = urlencode(values)
        if (web.get(form, "method") or "").lower() == "post":
            view.go(url, data.encode())
        else:
            view.go(urldefrag(url)[0].partition("?")[0] + "?" + data)
