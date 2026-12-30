"""browser.py [address]: shows pages from the web.

It runs with the limits in /limits/apps/browser.py: besides its own folder /home/browser, it can
only add new files to /home/downloads and connect to public addresses. Where else the user wants to save something,
the desktop puts it (/bin/saveas.py). No program from a page is ever run, unless its site is trusted (web/scripts.py). Bookmarks are files in /home/browser/bookmarks.

A page itself is in web/view.py, and one inside of another in web/frame.py; here is all that there is only once: the window
with its buttons, the history, and what is on its way from the net. The page is one part of the window, a "drawing"."""
import os
import sys
import time

import _image
import _web
import planpi
import png
import web.scripts
from choosing import free_name
from html import escape
from urllib.parse import quote_plus, unquote, urldefrag, urlsplit
from web.fetch import Fetcher, Private, Problem, Stopped, origin
from web.view import AT_ONCE, KINDS, LOOK, PATIENCE, View, clean_name
from window import Window, dialog

HOME = "/home/browser"
BOOKMARKS = HOME + "/bookmarks"
HOME_PAGE = "https://lite.duckduckgo.com/lite/"      # where duckduckgo.com/lite leads
EDIT_ADDRESS = planpi.F1 + 5, 12                     # F6, Ctrl+L
AT_ONE = 4                                          # what is on its way from one server
MAX_KEPT = 10 << 20                                 # bytes of pictures and styles that are kept in memory
TOP = 38                                            # height of the buttons


def keep_setting(name, value):
    """Changes a line of the settings file."""
    try:
        try:
            with open(HOME + "/settings") as f:
                lines = f.read().rstrip("\n").split("\n")
        except OSError:
            lines = []
        lines = [line for line in lines if line and not line.startswith(name + ":")] + [f"{name}: {value}"]
        planpi.replace(HOME + "/settings", None, "\n".join(lines) + "\n")
    except OSError:
        pass                                        # no room: then it holds until the browser closes


def read_settings():
    out = {"home": HOME_PAGE, "search": "https://lite.duckduckgo.com/lite/?q=", "pictures": "yes", "styles": "yes", "agent": "Mozilla/5.0 (compatible; simple text browser)"}
    try:
        with open(HOME + "/settings") as f:
            for line in f:
                name, colon, value = line.partition(":")
                if colon and value.strip():
                    out[name.strip()] = value.strip()
    except OSError:
        pass
    if out["home"] == "start":                      # what every file said before 0.44; "bookmarks" is the same page
        out["home"] = HOME_PAGE
    return out


def bookmarks(folder=BOOKMARKS):
    """The bookmarks as HTML: a file with an address in it is one, a folder holds more."""
    out = ["<ul>"]
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        names = []
    for name in names:
        path = f"{folder}/{name}"
        if os.path.isdir(path):
            out.append(f"<li><b>{escape(name)}</b>{bookmarks(path)}")
        else:
            try:
                with open(path) as f:
                    url = f.readline().strip()
            except (OSError, UnicodeError):
                continue
            out.append(f'<li><a href="{escape(url)}">{escape(name)}</a>')
    return "".join(out) + "</ul>"


def readable(url):
    """An address with letters instead of %CE%B1, where they are letters."""
    start = url.find("/", 8)
    out, at = [url[:max(start, 0)]], max(start, 0)
    while at < len(url):
        end, data = at, []
        while url[end:end + 1] == "%" and url[end + 1:end + 2] in tuple("89ABCDEFabcdef"):
            try:
                data.append(int(url[end + 1:end + 3], 16))
            except ValueError:
                break
            end += 3
        try:
            text = bytes(data).decode()
        except UnicodeError:
            text = ""
        if text and all(c.isalpha() for c in text):
            out.append(text)
            at = end
        else:
            end = max(end, at + 1)
            out.append(url[at:end])
            at = end
    return "".join(out)


def image_kind(data):
    """What a file with this picture ends with, by what is in it; None: not one that is known."""
    head = bytes(data[:300])
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if head[:3] == b"\xff\xd8\xff":
        return "jpg"
    if head[:4] == b"GIF8":
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return "svg" if _image.size(data) else None


def as_png(data, width, height, colors=()):
    """The picture as a PNG on white, in its own size; one without a size of its own in twice that on the page."""
    size = _image.size(data)
    if size and size[2][:3] != "svg":
        width, height = size[:2]
    else:
        width, height = width * 2, height * 2
    share = min(1, (2000000 / (width * height)) ** 0.5)
    width, height = max(1, int(width * share)), max(1, int(height * share))
    ppm = memoryview(_image.ppm(data, width, height, 0xFFFFFF, (0, 0, width, height), *colors))
    return png.encode(width, height, ppm[len(ppm) - width * height * 3:])


class Place:
    """An entry in the history."""

    def __init__(self, url, body=None):
        self.url, self.body, self.top, self.seen = url, body, 0, False
        self.page = self.state = None               # two with the same page need no loading; state: what a script keeps there


class Kept:
    """What came from the web lately, by its address. Only in memory."""

    def __init__(self, most):
        self.most, self.size, self.all = most, 0, {}

    def get(self, url):
        data = self.all.pop(url, None)
        if data is not None:
            self.all[url] = data                    # the last one used goes last
        return data

    def put(self, url, data):
        self.forget(url)
        if len(data) > self.most // 2:
            return
        self.all[url] = data
        self.size += len(data)
        while self.size > self.most:
            self.forget(next(iter(self.all)))

    def forget(self, url):
        self.size -= len(self.all.pop(url, b""))


def load_fonts():
    out = []
    for name in "sans", "serif", "mono":
        for style in "", "-bold", "-italic", "-bold-italic":
            with open(f"/lib/fonts/{name}{style}.font", "rb") as f:
                out.append(f.read())
    return _web.Fonts(out)


class Browser(View):
    def __init__(self):
        self.settings = read_settings()
        self.w = w = Window("Browser", width=1000, height=640, x=10, y=40, focus="address")
        for name, text, x, width in ("back", "\u2190", 6, 32), ("forward", "\u2192", 42, 32), ("again", "Stop", 78, 68), ("home", "Home", 150, 52):
            w.add("button", name, text, x=x, y=6, width=width, height=26)
        w.add("field", "address", x=208, y=6, width=-352, height=26)
        w.add("button", "scripts", "JS: off", x=-346, y=6, width=62, height=26)
        w.add("button", "images", x=-278, y=6, width=82, height=26)
        w.add("button", "look", "Plain", x=-192, y=6, width=54, height=26)
        w.add("button", "keep", "Bookmark", x=-132, y=6, width=80, height=26)
        w.add("button", "save", "Save", x=-48, y=6, width=42, height=26)
        w.add("drawing", "page", x=0, y=TOP, width=0, height=-22)
        w.add("text", "status", x=6, y=-18, width=-6)
        self.views, self.next_key = {0: self}, 1    # number: the page, for those that send each other something
        self.next_end = 0
        self.blobs = {}                             # address: (view, origin, kind, bytes), see web/scripts.py
        self.ports, self.lent = {}, {}              # the ends of the channels between them: who has one, and who gave it away
        super().__init__(self, 0, w["page"], "page")
        self.fonts = load_fonts()
        self.fetcher = Fetcher(self.check, self.settings["agent"])
        self.past, self.at = [], -1
        self.waiting = []                           # events that came while loading
        self.checked = self.told = 0
        self.stop = self.quiet = False              # whether loading should end; whether that must wait
        self.halted = False                         # the user pressed Stop
        self.cut = False                            # whether what is being saved is only the beginning
        self.scripting = False                      # a script is running
        self.todo = []                              # what they want to happen when they have finished: (view, what, ...)
        self.dialogs = 0                            # how many windows they have opened, since the user did something
        self.without = False                        # the next page is opened without them: there wasn't room for both
        self.alone = False                          # this page is shown without those inside of it: there wasn't room for all
        self.opened = 0                             # new connections, in this round of load()
        self.editing = False                        # the address, since this page was asked for
        self.typing = self                          # the page that keys are for
        self.cramped = False                        # it was too large for its styles
        self.kept, self.answers = Kept(MAX_KEPT), {}
        self.original = set()                       # servers that send a kind of picture that can't be shown, unless asked twice
        self.flying = []                            # (what, number, address, connection, since, view)
        self.styles = self.settings["styles"] == "yes"
        w["look"].text = "Plain" if self.styles else "Styled"
        self.images = self.settings["pictures"] == "yes"
        w["images"].text = "No images" if self.images else "Images"

    def status(self, text):
        try:
            self.w["status"].text = text[:200]
        except KeyError:
            sys.exit()                              # the window is gone

    def inside(self):
        """The size of what can be seen of a page, in pixels."""
        width, height = self.w.size()
        return max(width - 7, 100), max(height - TOP - 22, 100)

    def placing(self):
        return f"x: 0\ny: {TOP}\nwidth: 0\nheight: -22\n"

    # ---- while something is loading ----
    def check(self):
        now = time.ticks_ms()
        if time.ticks_diff(now, self.checked) >= 100:
            self.checked = now
            if not os.path.isdir(self.w.folder):
                sys.exit()
            for e in self.w.poll():
                self.meanwhile(e)
        if self.stop and (not self.quiet or self.scripting and self.halted):
            self.stop = False
            raise Stopped

    def meanwhile(self, e):
        if e.kind == "close":
            self.w.remove()
            sys.exit()
        view, _ = self.found(e.name)
        if e.kind == "scroll":
            if view:
                view.top = e.values[0]
        elif e.kind == "click" and e.name == "again" or e.kind == "key" and e.values[0] == 27:
            self.stop = self.halted = True
            self.waiting = []
        elif e.kind == "key" and e.values[0] in EDIT_ADDRESS:
            self.edit_address()                     # while the page goes on loading
        elif e.kind in ("resize", "click", "enter", "key", "press", "picture"):
            if e.kind == "press" and not self.quiet and (not view or not view.shown or view.web.hit(*e.values) < 0):
                return
            self.waiting.append(e)
            self.stop = True

    def progress(self, size, left):
        if time.ticks_diff(time.ticks_ms(), self.told) > 300:
            self.told = time.ticks_ms()
            self.status(f"Loading... {size // 1024} KB" + (f" of {(size + left) // 1024} KB" if left else ""))

    def edit_address(self):
        """Puts the cursor into the address, all of it selected."""
        self.editing = True
        self.serial += 1
        self.w["address"].set(select=self.serial)
        self.w.set(focus="address")

    # ---- going to a page ----
    def address(self, text):
        """What was typed: an address, or something to search for."""
        text = text.strip()
        if text in ("", "start", "bookmarks") or text.startswith("start:"):
            return "start"
        if "://" in text:
            return text
        host = text.split("/")[0].split("?")[0]
        name, _, port = host.partition(":")
        if " " not in text and ("." in name.strip(".") or name == "localhost" or port.isdigit() and name):
            return "https://" + text
        return self.settings["search"] + quote_plus(text)

    def go(self, url, body=None, place=None, again=False):
        """Loads a page. place: the one in the history to go to, else a new one. again: not the one kept in memory."""
        self.editing = self.halted = self.stop = False
        self.told = self.checked = time.ticks_ms()
        self.w["again"].text = "Stop"
        self.drop_flying()
        self.todo = []
        without, self.without = self.without, False
        try:
            answer, self.alone = None, False
            if url != "start":
                answer = self.answers.get(url) if place and not again and body is None else None
                if not answer:
                    self.status(f"Connecting to {urlsplit(url).hostname}...")
                    answer = self.fetcher.get(url, "POST" if body is not None else "GET", body, progress=self.progress)
                    if body is None and answer.status == 200 and len(answer.data) < 1 << 20:
                        self.answers.pop(url, None)
                        self.answers[url] = answer
                        if len(self.answers) > 6:
                            del self.answers[next(iter(self.answers))]
                url = answer.url
                self.status("Reading the page...")
            self.leave()
            self.typing = self
            place = place or self.new_place(url, body)
            if answer:
                tries = [(0, self.styles), (0, False), (1 << 20, False), (1 << 18, False)]      # the last ones if there is no room for all
                while tries:
                    most, styles = tries.pop(0)
                    try:
                        answer.cut = answer.cut or bool(most)
                        self.cramped = styles != self.styles
                        self.open(self.read(answer, most), url, place, answer, styles, not without and styles and not most)
                        self.load()
                        break
                    except MemoryError:
                        if self.frames and not self.alone:
                            self.alone = True       # it may fit without the others in it
                            tries.insert(0, (most, styles))
                        else:
                            without = without or self.scripts is not None   # or without its scripts
                        self.drop_flying()
                        self.kept = Kept(MAX_KEPT)
                        if not tries:
                            raise
            else:
                self.open(LOOK.encode() + self.start_page().encode(), url, place)
                self.load()
            self.tell_done()
        except Stopped:
            if not self.shown:                      # the one before is gone already
                self.show_problem(url, Problem("Loading was stopped."), place or self.new_place(url, body))
            if self.halted:
                self.stop_scripts()
            self.status("Stopped")
        except (Problem, OSError, ValueError, MemoryError, RuntimeError, Exception) as e:
            self.leave()
            self.show_problem(url, e, place or self.new_place(url, body))
            self.status("This page could not be opened")
        self.w["again"].text = "Reload"

    def go_on(self, url, replace):
        """A script opens another page. replace: this one doesn't stay in the history."""
        if replace:
            self.go(url, None, self.past[self.at], True)
        else:
            self.go(url)

    def again(self):
        """A script loads it again."""
        if self.past[self.at].body is None:
            self.go(self.url, None, self.past[self.at], True)

    def leave(self):
        """Remembers where the page was."""
        if 0 <= self.at < len(self.past) and self.shown:
            self.past[self.at].top = self.top

    def tell_done(self):
        if not self.answer:
            self.status("")
            return
        secure = "Encrypted connection" if self.url.startswith("https:") else "NOT ENCRYPTED: others can read and change this page"
        error = f" - the server says {self.answer.status}" if self.answer.status >= 400 else ""
        cut = " - only the beginning" if self.answer.cut or self.web.info()[3] else " - too large for its styles" if self.cramped else ""
        alone = " - too large for the pages in it" if self.alone else ""
        js, ran = self.scripts, ""
        if js:
            mistakes, others = 0, self.silent()
            for view in self.everyone():
                if view.scripts:
                    view.scripts.ran = False
                    mistakes += view.scripts.mistakes
            ran = " - JavaScript" + (" stopped" if js.stopped else "") + (f", {mistakes} mistakes" if mistakes else "") + (f", but not for {', '.join(others)}"[:80] if others else "")
        self.status(f"{secure} - {len(self.answer.data) // 1024} KB{error}{cut}{alone}{ran}")

    # ---- showing a page ----
    def show_problem(self, url, e, place):
        self.drop_flying()
        self.quiet = True
        try:
            self.open(LOOK.encode() + self.problem_page(url, e).encode(), url, place)
            self.first_show()
        finally:
            self.quiet = False

    def open(self, data, url, place, answer=None, styles=True, scripts=False):
        """Reads a page. It takes the place of the other one in the window when load() shows it."""
        self.close_page()
        self.answer, self.url, self.base, self.origin, self.secure = answer, url, url, origin(url), url[:6] == "https:"
        self.todo = []
        self.allowed = answer is not None and web.scripts.trusted(url)
        self.w["scripts"].text = "JS: on" if self.allowed else "JS: off"
        self.read_page(data, styles, scripts and self.allowed and answer.kind in ("text/html", "application/xhtml+xml"))
        self.place = place
        place.url, place.page = url, self.web
        self.at = self.past.index(place)

    def first_show(self):
        """Puts the page into the window."""
        super().first_show()
        place, url = self.place, self.url
        top, main = place.top or self.place_of(url.partition("#")[2]), self.web.find("<main>")
        if not top and main > self.size[1] and not place.seen:      # below long menus, which others show elsewhere
            top = main
        place.seen = True
        if not self.editing:
            self.w["address"].text = "" if url == "start" else readable(url)
            self.w.set(focus="page")
        title = self.web.info()[0] or urlsplit(url).hostname or "Browser"
        self.w.set(title=" ".join(title.split())[:80] + " - Browser")
        self.jump(top)

    def start_page(self):
        return f"""<title>Start</title><h1>Browser</h1><p>Type an address above, or what you want to search for.
            <h2>Bookmarks</h2>{bookmarks()}<p><small>They are files in /home/browser/bookmarks: the name is the name of the file, and the address
            is in it. The settings are in /home/browser/settings.</small>"""

    def problem_page(self, url, e):
        text = str(e)
        reason = getattr(e, "errno", None)
        if isinstance(e, Private):
            text = ("This is not a public address. The browser may not connect to this computer or to others near it; /limits/apps/browser.py "
                    "says so. To allow it, change its last line to \"network: yes\" and start the browser again.")
        elif "certificate" in text:
            text = f"The server could not prove that it is {urlsplit(url).hostname}: its {text}. Somebody may be pretending to be it, so nothing was sent."
        elif reason == -2:
            text = f"There is no computer with the name {urlsplit(url).hostname}."
        elif isinstance(e, TimeoutError):
            text = "The server does not answer."
        elif isinstance(e, MemoryError):
            text = "This page is too large for this browser."
        elif isinstance(e, ConnectionRefusedError):
            text = "The server refuses connections."
        elif reason in (100, 101, 113):
            text = "There is no connection to the network. /net/status tells more."
        elif not isinstance(e, Problem):
            text = f"{type(e).__name__}: {text}"
        return f"<title>Problem</title><h1>This page could not be opened</h1><p>{escape(text)}<p>{escape(url)}"

    def new_place(self, url, body):
        place = Place(url, body)
        self.past = self.past[max(0, self.at - 98):self.at + 1] + [place]
        return place

    # ---- what is missing ----
    def load(self):
        """Gets what is missing: the styles, then the pictures near what can be seen. Shows the page as soon as it makes sense."""
        begun = last = time.ticks_ms()
        drawn = None                                # where the pictures have been drawn
        while True:
            if self.stop:
                self.check()
            self.opened = 0
            styles = self.ask_styles()
            now = time.ticks_ms()
            if not self.shown and (not styles or time.ticks_diff(now, begun) > PATIENCE):
                self.first_show()
                last = time.ticks_ms()
            js = self.scripts if self.shown else None
            busy = js is not None and js.turn()
            inner = self.shown and self.turn_frames()
            worked = self.turn_workers()
            if busy or inner or worked:
                self.check()                        # many short ones would never let the user in
            if self.todo:
                return                              # run() does it, and comes back if this is still the page
            if js and self.web.changed():
                self.relayout = True
                if time.ticks_diff(time.ticks_ms(), last) <= 3 * self.took:     # they shouldn't wait for this all the time
                    self.check()
                    if not self.flying:
                        time.sleep(0.02)
                    else:
                        self.arrive()
                    continue
            more = self.shown and drawn is not None and self.ask_pictures()
            idle, since = not self.flying, time.ticks_diff(time.ticks_ms(), last)
            if self.shown:
                if self.restyle and not styles or self.relayout and (js or idle or since > max(1000, 4 * self.took)):
                    self.lay_out()
                    self.redraw = True
                    self.top = max(0, min(self.top, self.height - self.size[1]))
                    if js:
                        js.call("placed", self.top)
                if self.redraw and (idle or since > 250) or self.later and (idle and not more or drawn != self.top):
                    self.write()
                    last, drawn = time.ticks_ms(), None
                if drawn != self.top:
                    drawn = self.top
                    self.draw_pictures()
                    more = self.ask_pictures()
                if not self.flying and not more and not self.redraw and not self.relayout and not self.restyle and drawn == self.top and (not busy and not inner and not worked or self.settled(begun)):
                    return
            if self.flying and not busy and not worked and not (inner and not self.waits()):
                self.arrive()

    def busy(self, url):
        """Whether something from there has to wait: a new connection takes long, so there are few, and only one is
        opened before what came meanwhile is shown."""
        if len(self.flying) >= AT_ONCE:
            return True
        if url[:5] == "data:" or self.fetcher.is_open(url):
            return False
        host = urlsplit(url).netloc
        return self.opened > 0 or sum(1 for f in self.flying if urlsplit(f[2]).netloc == host) >= AT_ONE

    def settled(self, begun):
        """Whether all scripts have run, and pages and workers only go on talking to each other: that may never end."""
        return time.ticks_diff(time.ticks_ms(), begun) > 1000 and all(v.shown and (not v.scripts or v.scripts.settled()) for v in self.everyone())

    def waits(self):
        """Whether all that the pages inside still want has to wait for an answer."""
        return len(self.flying) >= AT_ONCE or not any(v.scripts and v.scripts.due() == 0 for v in self.everyone())

    def due(self):
        """ms until a script wants to go on, or -1."""
        all = [d for v in self.everyone() if v.scripts and v.shown for d in (v.scripts.due(), v.scripts.workers_due()) if d >= 0]
        return min(all) if all else -1

    def turn_workers(self):
        """A moment for those of all pages. Whether a page has something to do now."""
        more = False
        for v in self.everyone():
            if v.scripts and v.scripts.workers:
                more |= v.scripts.turn_workers()
        return more

    def calculating(self):
        return any(v.scripts and v.shown and v.scripts.workers_due() == 0 for v in self.everyone())

    def stop_scripts(self):
        """Until the page is loaded again."""
        for view in self.everyone():
            if view.scripts:
                view.scripts.stop()

    def silent(self):
        """The sites of the pages inside whose scripts would run if they were allowed, too."""
        return sorted({v.site for v in self.everyone() if v is not self and v.site and v.shown and not v.scripts})

    def forget(self, view):
        """Nothing goes to this page any more."""
        self.todo = [t for t in self.todo if t[0] is not view]
        self.ports = {end: v for end, v in self.ports.items() if v is not view}
        self.lent = {end: v for end, v in self.lent.items() if v is not view}
        self.blobs = {url: b for url, b in self.blobs.items() if b[0] is not view}
        if view is not self:
            self.drop_flying(view)

    def found(self, name):
        """The page that a part of the window belongs to, and the rest of its name: "page/frame12/field7"."""
        first, *more = name.split("/")
        view = self if first == "page" else None
        while view and more and more[0][:5] == "frame" and more[0][5:].isdigit():
            view = view.frames.get(int(more.pop(0)[5:]))
        return view, "/".join(more)

    def arrive(self):
        """Waits for the next answer, but not long."""
        due = self.due()
        i = self.fetcher.first([f[3] for f in self.flying], min(max(due, 10), 200) if due >= 0 else 200)
        if i is None:
            old = [f for f in self.flying if time.ticks_diff(time.ticks_ms(), f[4]) > 20000]
            if not old:
                return
            i = self.flying.index(old[0])
            if self.flying[i][3]:
                self.flying[i][3][0].close()        # this server doesn't answer any more
            what, number, url, _, _, view = self.flying.pop(i)
            data = connection = None
            if what in ("script", "fetch", "frame"):
                (view if what == "frame" else view.scripts).arrived(what, number, url, False)
                return
        else:
            what, number, url, connection, _, view = self.flying.pop(i)
            if what in ("script", "fetch", "frame"):
                (view if what == "frame" else view.scripts).arrived(what, number, url, connection)
                return
            try:
                data = view.get(url, connection, what)
            except Stopped:
                view.tried.discard(number if what == "picture" else None)
                raise
        if what == "sheet":
            if data is not None:
                self.kept.put(url, data)
            view.add_sheet(number, data)
            return
        source = view.numbers[number]
        if data and bytes(data[4:12]) in (b"ftypavif", b"ftypavis") and "?" not in url:    # some send this whatever they are asked for, but the
            self.original.add(urlsplit(url).hostname)                               # one it was made from to those who ask for that
            if view.ask("picture", number, url + "?original", KINDS):
                return
        if data:
            self.kept.put(source, data)
        view.add_picture(number, source, data)

    def drop_flying(self, of=None):
        """These can be asked for again. of: only those of one page."""
        for what, number, _, connection, _, view in self.flying:
            if of and view is not of:
                continue
            if what == "picture":
                view.tried.discard(number)
            elif what == "sheet":
                view.sheets -= 1
            if connection:
                connection[0].close()
        self.flying = [f for f in self.flying if of and f[5] is not of]

    # ---- what the user does ----
    def move(self, step):
        to = self.at + step
        if not 0 <= to < len(self.past):
            return
        place = self.past[to]
        if place.body is not None and dialog("Browser", "This page is the answer to a form. Send it again?", ("Send", "Cancel")) != "Send":
            return
        same = self.scripts and place.page is self.web
        if place.body is None and self.answer and (same or urldefrag(place.url)[0] == urldefrag(self.url)[0]):
            self.leave()
            self.at, self.url, self.place = to, place.url, place
            if self.scripts:
                self.scripts.call("moved", place.url, place.state)
            self.w["address"].text = readable(place.url)
            self.jump(place.top)
            return
        self.go(place.url, place.body, place)

    def push(self, url, state, replace):
        """A script changes the address, without loading anything: history.pushState()."""
        if replace:
            place = self.past[self.at]
            place.url = url
        else:
            self.past[self.at].top = self.top
            self.past = self.past[max(0, self.at - 98):self.at + 1]
            place = Place(url)
            self.past.append(place)
            self.at = len(self.past) - 1
        place.state, place.page, place.seen = state, self.web, True
        self.place, self.url = place, url
        if not self.editing:
            self.w["address"].text = readable(url)

    def show_fragment(self, url, fragment):
        del self.past[self.at + 1:]
        place = Place(url, self.past[self.at].body)
        place.page = self.web
        self.past.append(place)
        self.at += 1
        self.place, self.url = place, url
        if self.scripts:
            self.scripts.call("moved", url, None)
        self.w["address"].text = readable(url)
        self.jump(self.place_of(fragment))

    # ---- which sites may run scripts ----
    def change_scripts(self):
        """For the site of this page, and only for that."""
        name = web.scripts.site(self.url) if self.answer else ""
        if not name:
            self.status("Open a page of the site first: JavaScript is allowed for one site at a time")
            return
        allowed, others = web.scripts.trusted(self.url), self.silent()[:5]
        if allowed and others and self.scripts:
            text = (f"JavaScript runs on the pages of {name}.\n\nThis page shows others inside of it, for which it is off:\n"
                    + "".join(f"    {other}\n" for other in others) + "\nIf you allow them, all pages of these sites may run JavaScript,\nalso when you open them yourself.")
            choice = dialog("JavaScript", text, ("Allow them", "All off", "Cancel"))
            if choice == "Allow them":
                try:
                    for view in list(self.everyone()):
                        if view is not self and view.site in others:
                            web.scripts.trust(view.real, True)
                except OSError as e:
                    self.status(f"This could not be written: {e}")
                    return
                self.reload()
            if choice != "All off":
                return
        if not allowed:
            text = (f"Allow JavaScript on the pages of {name}?\n\nOnly for sites you trust: their programs, and those they\nbring along from others, run "
                    "on these pages and see what\nyou type there. They can't reach your files or other windows.\n"
                    + ("" if self.url[:6] == "https:" else "\nThis page is NOT ENCRYPTED: anybody on the way could put\nprograms of their own into it.\n") + f"\nIt is remembered as the file {web.scripts.TRUSTED}/{name}")
            if dialog("JavaScript", text, ("Allow", "Cancel")) != "Allow":
                return
        try:
            web.scripts.trust(self.url, not allowed)
        except OSError as e:
            self.status(f"This could not be written: {e}")
            return
        self.reload()

    def reload(self):
        self.leave()
        place = self.past[self.at]
        if place.body is None or dialog("Browser", "This page is the answer to a form. Send it again?", ("Send", "Cancel")) == "Send":
            self.go(place.url, place.body, place, True)

    # ---- bookmarks and files ----
    def keep(self):
        """A new bookmark: a file."""
        if self.url == "start":
            return
        name = dialog("Bookmark", "Name of the bookmark:", ("Add", "Cancel"), (self.web.info()[0] or urlsplit(self.url).hostname)[:60])
        name = (name or "").replace("/", "-").strip().lstrip(".")[:60]
        if name:
            try:
                os.makedirs(BOOKMARKS, exist_ok=True)
                with open(f"{BOOKMARKS}/{name}", "w") as f:
                    f.write(self.url + "\n")
                self.status(f"In {BOOKMARKS}/{name}")
            except OSError as e:
                self.status(f"The bookmark could not be written: {e}")

    def image_action(self, view, what, x, y):
        """A choice in the menu of the right button over a picture."""
        found = view.web.picture_at(x, y)
        if not found:
            return self.status("There is no image any more at this place")
        number, width, height = found
        url, colors = view.numbers.get(number, ""), ()
        if what == 2:
            if urlsplit(url).scheme not in ("http", "https"):
                return self.status("This image is a part of the page, without an address of its own: it can be copied or downloaded")
            return self.go(url)
        self.status("Getting the image...")
        try:
            if number < 0:
                data, *colors = view.web.svg(-number)
            else:
                data = view.at_hand(url)
                if data is None and url:
                    data = view.get(view.asked_address(url), None, "picture")
        except Stopped:
            return self.status("Stopped")
        end = image_kind(data) if data else None
        if not end:
            return self.status("This image can't be had")
        if what == 1:
            name = clean_name(unquote(urlsplit(url).path.rpartition("/")[2])) if url[:5] != "data:" else ""
            stem, dot, old = name.rpartition(".")
            if old.lower() not in (end, "jpeg" if end == "jpg" else end):
                name = (stem if dot and old.lower() in ("png", "jpg", "jpeg", "gif", "webp", "svg", "avif") else name) or "image"
                name += "." + end
            return self.keep_file(name, data)
        try:
            if end not in ("png", "jpg", "gif"):    # others know these
                data = as_png(data, width, height, colors)
            file = view.part.folder + "/copied"   # the desktop takes it, because the user has asked for it
            if os.path.exists(file):
                os.remove(file)
            with open(view.part.folder + "/.copied", "wb") as f:
                f.write(data)
            os.rename(view.part.folder + "/.copied", file)
            self.status("The image is copied: Ctrl+V puts it into a document of the Writer")
        except (OSError, ValueError, MemoryError):
            self.status("This image can't be copied: it is too large, or damaged")

    def save(self):
        """Saves what is shown."""
        if self.answer:
            self.keep_file(self.file_name(self.answer), self.answer.data, self.answer.cut)

    def keep_file(self, name, data, cut=False):
        """The desktop asks the user where it goes, and puts it there: this program can't. See /bin/saveas.py."""
        folder = self.w.folder
        if planpi.space() or (planpi.real("/windows") or "").startswith("/far/"):
            return self.keep_here(name, data, cut)      # other files there than the desktop has
        self.cut = cut
        try:
            planpi.take(folder + "/saved as")
            with open(folder + "/.save as", "wb") as f:
                f.write(data)
            planpi.replace(folder + "/save as", None, name)
        except (OSError, MemoryError) as e:
            self.status(f"{name} can't be saved: {e}")
            return
        self.status(f"Choose where {name} goes")
        start = time.ticks_ms()
        while time.ticks_diff(time.ticks_ms(), start) < 5000:
            seen = planpi.changes(folder)
            if not planpi.changes(folder + "/save as"):
                return                              # the desktop has it
            planpi.wait_change(folder, seen, 1)
        if planpi.take(folder + "/save as") is not None:
            if os.path.exists(folder + "/.save as"):
                os.remove(folder + "/.save as")
            self.keep_here(name, data, cut)         # nobody asks

    def look_saved(self):
        """What became of it."""
        said = planpi.take(self.w.folder + "/saved as")
        if said:
            self.status(said + (" - only the beginning, it is too large" if self.cut and said.startswith("Saved") else ""))

    def keep_here(self, name, data, cut):
        """Puts it into /home/downloads, always as a new file."""
        path = "/home/downloads/" + free_name("/home/downloads", name)
        try:
            with open(path, "xb") as f:
                f.write(data)
            self.status(f"Saved as {path}" + (" - only the beginning, it is too large" if cut else ""))
        except OSError as e:
            self.status(f"{path} could not be written: {e}")

    def change_look(self):
        """With the styles of the page, or without them."""
        self.styles = not self.styles
        self.w["look"].text = "Plain" if self.styles else "Styled"
        if not self.answer:
            return
        self.cramped = False
        for view in self.everyone():
            view.styled, view.hidden, view.relayout = self.styles, False, view is not self
        self.lay_out_again()

    def change_images(self):
        """With pictures, or without; the browser remembers it."""
        self.images = not self.images
        self.w["images"].text = "No images" if self.images else "Images"
        keep_setting("pictures", "yes" if self.images else "no")
        for view in self.everyone():
            view.relayout = view is not self
        if self.answer:
            self.lay_out_again()

    # ---- events ----
    def handle(self, e):
        view, part = self.found(e.name)
        up = self.typing if e.kind == "key" else view if e.kind in ("press", "enter") else None
        while up:                                   # what is in a page belongs to it
            up.acted, up = time.ticks_ms(), up.parent
        if e.kind == "scroll":
            self.halted = False
            if view:
                view.top = e.values[0]
                if view.scripts and view.shown:
                    view.scripts.call("scrolled", view.top)
        elif e.kind in ("picture", "press"):
            if view and view.shown and not part:
                self.typing = view
                if e.kind == "press":
                    view.press(*e.values)
                else:
                    self.image_action(view, *e.values)
        elif e.kind == "change":
            if view and part[:5] == "field":
                view.typed(int(part[5:]))
        elif e.kind == "enter":
            if e.name == "address":
                self.go(self.address(self.w["address"].text))
            elif view and part[:5] == "field":
                view.enter(int(part[5:]))
        elif e.kind == "click":
            if e.name == "back":
                self.move(-1)
            elif e.name == "forward":
                self.move(1)
            elif e.name == "again" and self.at >= 0:
                self.reload()
            elif e.name == "scripts":
                self.change_scripts()
            elif e.name == "look":
                self.change_look()
            elif e.name == "images":
                self.change_images()
            elif e.name == "home":
                self.go(self.address(self.settings["home"]))
            elif e.name == "keep":
                self.keep()
            elif e.name == "save":
                self.save()
        elif e.kind == "resize":
            if self.inside() != self.size:
                self.lay_out_again()
                if self.scripts:
                    self.scripts.call("resized")
        elif e.kind == "key":
            k, view = e.values[0], self.typing if self.typing.shown else self
            if view.shown and k not in EDIT_ADDRESS and not view.key(k):
                return
            if (k == 9 or k == 9 | planpi.SHIFT) and view.shown:
                view.choose_link(1 if k == 9 else -1)
            elif k == 10 and view.chosen >= 0:
                view.act(view.chosen)
            elif k == 8:
                self.move(-1)
            elif k == 4:                            # Ctrl+D, Ctrl+R, Ctrl+S
                self.keep()
            elif k == 18:
                self.handle(type(e)("click again"))
            elif k == 19:
                self.save()
            elif k in EDIT_ADDRESS:
                self.edit_address()

    def load_more(self):
        """What can be seen now and isn't there yet, or was interrupted."""
        if not self.shown or self.halted:
            return
        self.told = time.ticks_ms()
        self.opened = 0
        self.ask_styles()
        self.ask_pictures()
        long = any(f[0] != "fetch" and f[5] is self for f in self.flying)
        if long:
            self.w["again"].text = "Stop"
        try:
            self.load()
            if long or any(v.scripts and v.scripts.ran for v in self.everyone()):
                self.tell_done()
        except Stopped:
            if self.halted:
                self.drop_flying()
                self.stop_scripts()
                self.status("Stopped")
        except MemoryError:
            self.without = self.alone or not self.frames
            self.go(self.url, None, self.past[self.at])
        if long:
            self.w["again"].text = "Reload"

    def tick(self):
        """Nothing happened but a timer of a page, or something that one has sent to another."""
        more = self.turn_workers() or bool(self.flying)
        try:
            for view in self.everyone():
                js = view.scripts
                if js and view.shown:
                    more |= js.turn() or bool(js.wanted or js.scripts) or any(w.wants() for w in js.workers.values()) or view.web.changed()
        except Stopped:
            self.stop_scripts()
            return
        if more:
            self.load_more()

    def wait(self):
        """How many seconds there is nothing to do, unless something happens; None: no end is known."""
        due = -1 if self.halted or not self.shown else self.due()
        return None if due < 0 else 0.001 if self.calculating() else max(due, 20) / 1000

    def run(self, start):
        self.go(self.address(start))
        while True:
            seen = planpi.changes(self.w.folder)
            if not seen:
                return
            if planpi.changes(self.w.folder + "/saved as"):
                self.look_saved()
            if self.todo:
                (view, *what), *self.todo = self.todo
                view.do(*what)
                if not self.todo:
                    self.load_more()
                continue
            events, self.waiting, self.stop = self.waiting + self.w.poll(), [], False
            for e in events:
                if e.kind == "close":
                    self.w.remove()
                    return
                self.handle(e)
            wait = self.wait()
            if events or self.todo:
                if not self.todo:
                    self.load_more()
            elif not self.waiting:
                if planpi.wait_change(self.w.folder, seen, *(() if wait is None else (wait,))) == seen:
                    self.tick()


def limited():
    """Whether the kernel limits this program. Without its file in /limits it could do anything."""
    try:
        os.listdir("/")
        return False
    except PermissionError:
        return True


if __name__ == "__main__":
    if not limited():
        dialog("Browser", "The browser only runs with limits, and the file\n/limits/apps/browser.py, which sets them, is missing\nor allows everything. WINDOWS.md says what is in it.")
        sys.exit("browser: /limits/apps/browser.py is missing")
    browser = Browser()
    try:
        browser.run(" ".join(sys.argv[1:]) or browser.settings["home"])
    finally:
        browser.fetcher.close()
        browser.w.remove()
