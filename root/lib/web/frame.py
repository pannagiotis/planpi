"""A page inside of another one: <iframe>.

It is a part inside of the part of the page around it, /windows/Browser/page/frame12, so the desktop cuts it off at its
edges and scrolls it. It shares nothing with the page around it: it has its own tree and its own scripts, with an
engine of their own, and the two can only send each other messages (web/scripts.py), as pages of different sites
may. Its scripts run only if those of the page around it do and its own site is trusted, too."""
import os
import time
from html import escape
from urllib.parse import urldefrag, urlsplit

import web.scripts
from web.fetch import Problem, Stopped, origin, same_site
from web.view import LOOK, MAX_PIXELS, PATIENCE, View, inside_address
from window import Part

MAX_FRAMES, MAX_DEEP = 10, 3                        # on the whole page; in each other
MAX_FRAME = 1 << 20                                 # bytes of one page


class Frame(View):
    most_pixels = MAX_PIXELS // 4

    def __init__(self, parent, node):
        b, name = parent.b, f"frame{node}"
        super().__init__(b, b.next_key, Part(f"{parent.part.folder}/{name}"), f"{parent.name}/{name}", parent)
        b.views[b.next_key] = self
        b.next_key += 1
        self.node, self.number = node, MAX_FRAMES   # which <iframe> it is, and the how many-th on the page
        self.source = None                          # what the <iframe> says is in it; None: nobody has looked yet
        self.sandbox = None                         # what that allows, if it doesn't allow everything: a set of words
        self.box = 0, 0, 0, 0                       # where it is seen on the page around it
        self.whole = 0, 0                           # its size, also of what is cut off
        self.there = False                          # whether its folder is
        self.lazy = self.still = False              # it can wait until it is seen; it is never scrolled
        self.real = ""                              # the address it came from, or that of the page which wrote it
        self.begun = self.last = 0
        self.resized = False

    # ---- its place on the page around it ----
    def place(self, x, y, w, h, whole_w, whole_h):
        source = self.says()
        old, self.box = self.box, (x, y, w, h)
        if (whole_w, whole_h) != self.whole and whole_w:
            self.whole = whole_w, whole_h
            self.relayout = self.resized = self.web is not None
        if w and not self.there:
            try:
                os.mkdir(self.part.folder)
            except OSError:
                return
            self.there = self.redraw = True
            self.write()
        elif not w and self.there:
            self.empty()
            self.part.remove()
            self.there = False
        elif w and self.box != old:
            self.part.set(x=x, y=y, width=w, height=h)
        if source != self.source:
            self.source = source
            self.begin()

    def says(self):
        """What the <iframe> has for it."""
        return self.parent.web.get(self.node, "src"), self.parent.web.get(self.node, "srcdoc")

    def placing(self):
        x, y, w, h = self.box
        return f"x: {x}\ny: {y}\nwidth: {w}\nheight: {h}\n"

    def inside(self):
        return self.whole if self.whole[0] else (300, 150)

    def near_enough(self):
        """Whether it is worth getting now: what nobody sees matters only to scripts."""
        x, y, w, h = self.box
        high, top = self.parent.size[1], self.parent.top
        if self.parent.runs() and not self.lazy:
            return True
        return w > 2 and h > 2 and y < top + 2 * high and y + h > top - high

    def close(self):
        self.close_page()
        self.b.views.pop(self.ident, None)
        if self.b.typing is self:
            self.b.typing = self.b
        if self.there:
            self.there = False
            self.part.remove()

    # ---- what is in it ----
    def begin(self):
        """What the <iframe> says."""
        web, node = self.parent.web, self.node
        src, text = (self.source[0] or "").strip(), self.source[1]
        words = web.get(node, "sandbox")
        self.sandbox = None if words is None else set(words.lower().split())
        self.called = web.get(node, "name") or ""
        self.lazy = (web.get(node, "loading") or "").lower() == "lazy"
        self.still = (web.get(node, "scrolling") or "").lower() == "no"
        deep, up = 1, self.parent
        while up.parent:
            deep, up = deep + 1, up.parent
        low = src[:11].lower()
        if deep > MAX_DEEP:
            self.close_page()
        elif text is not None:
            self.written(text)
        elif not src or low[:6] == "about:" or low == "javascript:":
            self.close_page()
            self.parent.b.todo.append((self.parent, "came", node))     # an empty one is there at once
        elif low[:5] == "data:":
            self.from_data(src)
        else:
            self.go(self.parent.whole_address(src))

    def fill(self, text):
        """A script of the page around it has written it."""
        if len(text) < MAX_FRAME:
            self.source = self.says()
            self.written(text)

    def written(self, text):
        """A page that the one around it brings along: it belongs to the same site."""
        up = self.parent
        self.show(text.encode(), "about:srcdoc", up.base, up.real if up is not self.b else up.url, up.origin)

    def from_data(self, address):
        kind = address[5:].split(",")[0].split(";")[0].strip().lower()
        if kind in ("text/html", "application/xhtml+xml"):
            self.show(inside_address(address), "about:blank", self.parent.base, "", "null")
        elif kind[:6] == "image/":
            self.show(f'<img src="{escape(address)}">'.encode(), "about:blank", self.parent.base, "", "null")
        else:
            self.show(b"<pre>" + escape(inside_address(address)[:1 << 18].decode("utf-8", "replace")).encode() + b"</pre>", "about:blank", self.parent.base, "", "null")

    def go(self, url, body=None):
        """Another page, in here. It isn't in the history: "back" leaves the whole page."""
        if self.b.secure and url[:5] == "http:":
            url = "https:" + url[5:]
        self.b.drop_flying(self)
        self.want = url, body

    def go_on(self, url, replace):
        self.source = self.says()
        self.go(url)

    def again(self):
        if self.url[:4] == "http":
            self.go(self.url)
        else:
            self.begin()

    def push(self, url, state, replace):
        self.url = url
        if url[:4] == "http":
            self.real = url

    def show_fragment(self, url, fragment):
        self.push(url, None, True)
        if self.scripts:
            self.scripts.call("moved", url, None)
        self.jump(self.place_of(fragment))

    def across(self, url):
        view = self
        while view.parent:
            if view is not self and not same_site(view.real, self.b.url):
                return True                         # somebody else is in between
            view = view.parent
        return not same_site(url, self.b.url)

    def arrived(self, what, want, url, connection):
        """There is an answer, or connection is False."""
        body = want[1]
        try:
            if connection is False:
                raise TimeoutError
            answer = self.b.fetcher.get(url, "POST" if body is not None else "GET", body, limit=MAX_FRAME, asked=connection, across=self.across, strict=self.b.secure)
            self.refuse(answer)
        except Stopped:
            if body is None:
                self.want = want                    # again, when what the user did is done
            raise
        except Exception as e:
            self.problem(url, e)
            return
        self.answer = answer
        self.show(self.read(answer), answer.url, answer.url, answer.url, origin(answer.url), answer)

    def refuse(self, answer):
        """Sites can say that their pages mustn't be in others: there they could be used to deceive."""
        around, up = [], self.parent
        while up:
            around.append(up.origin)
            up = up.parent
        own, rules = origin(answer.url), []
        for line in answer.headers.get_all("Content-Security-Policy", []):
            for policy in line.split(","):
                for rule in policy.split(";"):
                    words = rule.split()
                    if words and words[0].lower() == "frame-ancestors":
                        rules.append(words[1:])
                        break
        for words in rules:
            if not all(any(allows(w, o, own) for w in words) for o in around):
                raise Refused
        if not rules:
            for line in answer.headers.get_all("X-Frame-Options", []):
                for word in line.lower().split(","):
                    if word.strip() == "deny" or word.strip() == "sameorigin" and any(o != own for o in around):
                        raise Refused

    def problem(self, url, e):
        text = ("This site doesn't allow its pages to be shown inside of others." if isinstance(e, Refused) else "The server does not answer." if isinstance(e, TimeoutError)
                else str(e) if isinstance(e, Problem) and str(e) else "This part of the page could not be loaded.")
        self.show(f'{LOOK}<body style="margin:8px"><small>{escape(text)} <a href="{escape(url)}" target="_top">{escape(urlsplit(url).hostname or "")}</a></small>'.encode(), url, url, "", "null")

    def show(self, data, url, base, real, owner, answer=None):
        """Reads it; turn() does the rest."""
        self.close_page()
        self.url, self.base, self.real, self.answer, self.site = url, base, real, answer, ""
        self.origin = owner if self.sandbox is None or "allow-same-origin" in self.sandbox else "null"
        self.secure = self.parent.secure or url[:6] == "https:"
        self.top, self.jump_to, self.begun, self.automatic = 0, "0 0", time.ticks_ms(), 0
        if urlsplit(url).fragment:
            self.jump_to = None
        page = answer is None and owner != "null" or url == "about:blank" or answer is not None and answer.kind in ("text/html", "application/xhtml+xml")
        may = page and self.parent.runs() and (self.sandbox is None or "allow-scripts" in self.sandbox)
        if may and answer:
            self.site = web.scripts.site(url)
            may = web.scripts.trusted(url)
        was, self.b.quiet = self.b.quiet, True
        try:
            self.read_page(bytes(data), self.b.styles, may)
            self.answer = answer or True            # its styles and pictures are got, too
        except MemoryError:
            self.too_large()
        finally:
            self.b.quiet = was

    def too_large(self):
        self.close_page()
        self.answer = None
        if self.there:
            self.empty()
            self.write()

    def write(self):
        if not self.there:
            return
        if self.web and self.shown:
            if self.still:
                self.height = min(self.height, self.box[3])
            super().write()
            return
        try:                                        # nothing yet
            with open(self.part.folder + "/contents", "w") as f:
                f.write(f"kind: drawing\n{self.placing()}background: #ffffff\n\n")
        except OSError:
            pass

    def turn(self):
        """Goes on with it for a moment. Returns whether there is more to do at once."""
        b = self.b
        if self.want and self.near_enough():
            if b.busy(self.want[0]):
                return True
            want, self.want = self.want, None
            url, body = want
            more = {} if body is None else {"Content-Type": "application/x-www-form-urlencoded"}
            cookies = b.fetcher.cookies.get(url, across=self.across(url))
            if cookies:
                more["Cookie"] = cookies
            if not self.ask("frame", want, url, "text/html,*/*;q=0.5", "GET" if body is None else "POST", body, more):
                self.problem(url, Problem(""))
        if not self.web:
            return False
        try:
            return self.go_ahead()
        except MemoryError:
            self.too_large()
            return False

    def go_ahead(self):
        styles = self.ask_styles()
        if not self.shown:
            if styles and time.ticks_diff(time.ticks_ms(), self.begun) < PATIENCE:
                return False
            self.first_show()
            if self.jump_to is None:
                self.top = max(0, min(self.place_of(urldefrag(self.url)[1]), self.height - self.size[1]))
                self.jump_to = f"{self.top} 1"
            self.redraw = True
            self.last = time.ticks_ms()
            if not self.scripts:
                self.b.todo.append((self.parent, "came", self.node))
        js = self.scripts
        more = js is not None and js.turn()
        if js and self.web.changed():
            self.relayout = True
        if self.restyle and not styles or self.relayout:
            if time.ticks_diff(time.ticks_ms(), self.last) > 3 * self.took or not js:
                self.lay_out()
                self.last = time.ticks_ms()
                self.top = max(0, min(self.top, self.height - self.size[1]))
                self.redraw = True
                if js:
                    js.call("placed", self.top)
                    if self.resized:
                        js.call("resized")
                self.resized = False
            else:
                more = True
        if self.redraw or self.later:
            if self.there:
                self.write()
            else:
                self.redraw = self.later = False
                self.place_frames()                 # there may be some that nobody sees, either
        if self.there:
            self.draw_pictures()
            more |= self.ask_pictures()
        return more | self.turn_frames()


class Refused(Problem):
    pass


def allows(word, other, own):
    """Whether a source in a Content-Security-Policy means the origin other. own: that of the page which says so."""
    word = word.lower()
    if word == "'self'":
        return other == own
    if other == "null" or word[:1] == "'":
        return False
    scheme, _, host = other.partition("://")
    if word == "*":
        return True
    if word[-1:] == ":":
        return word == scheme + ":"
    asked, there, rest = word.partition("://")
    if not there:
        asked, rest = own.partition("://")[0], word
    if asked != scheme and not (asked == "http" and scheme == "https"):
        return False
    host, _, port = host.partition(":")
    name, _, wanted = rest.partition("/")[0].partition(":")
    usual = "443" if scheme == "https" else "80"
    if wanted != "*" and (wanted or usual) != (port or usual):
        return False
    return host == name or name[:2] == "*." and host.endswith(name[1:])
