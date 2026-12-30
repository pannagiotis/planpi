"""Web Workers: scripts that a page starts beside its own, to calculate something while the page goes on.

A worker has an engine of its own, with its own memory and its own stack, so it can be stopped in the middle of whatever
it is doing (src/python/webjs.c, "workers"). Nothing here runs at the same time: the browser gives each worker a moment,
again and again, in between looks after the user and the page. When a worker wants something that takes long, such as
another script, it stops there until that has come, and nobody else waits.

It may do less than its page: fetch from the network under the same rules, and exchange messages with those that gave
it a port. It has no page, no windows, no cookies to read and no storage.
"""
import json
import time
from urllib.parse import urlsplit

import _web
from web.fetch import origin
from web.scripts import MAX_CODE, MAX_LETTER, MAX_SCRIPT, MAX_SCRIPTS, Script, Scripts, code
from web.view import View, inside_address

MAX_WORKERS = 6                                     # of the page in the window and all inside of it
MAY = {"address", "base", "origin", "name", "agent", "text", "bytes", "random", "resolve", "console", "blob", "blobkind", "blobdata", "unblob", "answered", "fetch", "channel",
       "through", "again", "import", "module", "fetchnow", "reply", "wrong", "broke", "close"}
LATER = ...                                         # what host() returns if the answer comes later


class Seat:
    """What a worker has instead of a view: Scripts and the browser look here."""
    frames = {}

    def __init__(self, page, url, name, number):
        self.b, self.parent, self.page = page.b, page.v, page
        self.url = self.base = self.real = url
        self.called, self.name = name, f"{page.v.name}/worker{number}"
        self.origin = "null" if url[:5] == "data:" else page.origin
        self.secure, self.ident = page.v.secure, -1
        self.scripts = self.web = None

    def ask(self, *what):
        return View.ask(self, *what)

    def across(self, url):
        return self.parent.across(url)


class Worker(Scripts):
    def __init__(self, page, url, module, name, number):
        seat = Seat(page, url, name, number)
        seat.scripts = self
        super().__init__(seat)
        self.page, self.number = page, number
        self.main = Script(-1, url, "module" if module else "")
        self.news = []                              # what has come from the network: (function of worker.js, ...)
        self.scripts = [self.main]                  # what still has to come: its script, and those that this wants
        self.last = None                            # the one that it waits for
        self.working = self.closing = False
        self.when = None                            # the time of its next timer; None: it has none
        self.gone = False
        self.waiting = 0                            # how many of its requests it waits for: 0 or 1

    # ---- its life ----
    def end(self):
        """At once, whatever it is doing."""
        if self.gone:
            return
        self.gone = self.stopped = True
        self.page.workers.pop(self.number, None)
        self.b.forget(self.v)
        self.inbox, self.news, self.scripts, self.wanted, self.asked = [], [], [], [], {}
        if self.web:
            self.web.close()
            self.web = None

    def fail(self, text):
        """The page is told. None: its script can't be had."""
        self.bring(self.page.v, "broke", self.number, text, "")

    def start(self):
        s = self.main
        if s.code is False:
            self.say("error", "its script can't be loaded: " + s.url[:200])
            self.fail(None)
            self.end()
            return
        self.web = _web.Page(b"", self.b.fonts, None, True, True)
        self.web.worker(self.host, code("worker"))
        self.working = True

    def call(self, what, *args):
        """Scripts calls this for what has come: here it waits for its turn."""
        self.news.append((what, *args))

    def turn(self, ms):
        """Goes on for so long. Whether something has come of it for its page."""
        if self.gone:
            return False
        if self.page.stopped or self.stopped:
            self.end()
            return True
        until, was = time.ticks_add(time.ticks_ms(), ms), len(self.page.inbox)
        try:
            self.ask()
            while not self.gone:
                left = time.ticks_diff(until, time.ticks_ms())
                if left <= 0 or not self.working and not self.next_work():
                    break
                if self.gone:
                    break
                state, due = self.web.go(left)
                if state == 0:
                    self.working = False
                    self.when = time.ticks_add(time.ticks_ms(), due) if due >= 0 else None
                    if self.closing:
                        self.stopped = True
                elif state == 2:
                    break
                if self.stopped:
                    self.end()
            if not self.gone:
                self.ask()
        except MemoryError:
            self.say("error", "out of memory")
            self.fail("out of memory")
            self.end()
        return self.gone or len(self.page.inbox) > was

    def next_work(self):
        """Begins with something, if there is anything to do."""
        if not self.web:
            if self.main.code is None:
                return False
            self.start()
            return True
        if self.main:
            s, self.main = self.main, None
            self.web.begin(s.code, s.url if s.url[:5] != "data:" else "data:", s.kind == "module")
        elif self.news:
            self.web.begin_call(*self.news.pop(0))
        elif self.inbox:
            letter = self.inbox.pop(0)
            self.heavy -= len(letter[-2])
            self.web.begin_call(*letter)
        elif self.when is not None and time.ticks_diff(self.when, time.ticks_ms()) <= 0:
            self.web.begin_call("tick")
        else:
            return False
        self.working = True
        return True

    def wants(self):
        """Whether something has to be asked for that couldn't be yet."""
        return bool(self.wanted) or any(not s.asked for s in self.scripts)

    def due(self):
        """ms until it can go on, or -1: something has to come first, and the browser looks for that anyway."""
        if self.gone:
            return -1
        if not self.web:
            return -1 if self.main.code is None else 0
        if self.working:
            return -1 if self.waiting else 0
        if self.main or self.news or self.inbox:
            return 0
        return -1 if self.when is None else max(0, time.ticks_diff(self.when, time.ticks_ms()))

    # ---- what it asks for ----
    def host(self, kind, *a):
        if kind not in MAY:
            return None
        self.waiting = 0
        out = super().host(kind, *a)
        if out is LATER:
            self.waiting = 1
        return out

    def say(self, kind, text):
        super().say(kind, text)
        self.page.mistakes += kind == "error"

    on_console = say

    def on_wrong(self, text):
        """From the engine: a script couldn't go on."""
        text = text or "out of memory"
        self.say("error", text)                     # if it took too long, that is the end of it
        self.fail(text)

    def on_broke(self, text):
        self.fail(text or "a mistake")

    def on_reply(self, data, ports):
        if len(data) <= MAX_LETTER and self.give(ports, self.page.v):
            self.bring(self.page.v, "heard", self.number, data, ports)

    def on_close(self):
        self.closing = True

    def on_resolve(self, base, name):
        if base[:5] in ("blob:", "data:") and "://" not in name:
            return None
        return super().on_resolve(base, name)

    def get_script(self, url, module):
        self.count += 1
        if self.count > MAX_SCRIPTS or self.size > MAX_CODE:
            return None
        data = self.inside(url)
        if data is None:
            data = self.b.kept.get(url)
        if data is None:
            self.last = Script(-1, url, "")
            self.scripts.append(self.last)
            return LATER
        self.size += len(data)
        return self.on_text(data)

    def on_import(self, url):
        return self.get_script(url, False)

    def on_module(self, url):
        return self.get_script(url, True)

    def on_fetchnow(self, method, url, headers, body):
        one = self.request(0, url, method, headers, body, "cookies")
        if isinstance(one, str):
            self.say("error", f"{url[:200]}: {one}")
            return None
        self.wanted.append(one)
        return LATER

    # ---- what comes from the network ----
    def ask(self):
        super().ask()
        for s in self.scripts[:]:
            if s.code is None:
                continue
            self.scripts.remove(s)
            if s is self.main:
                if s.code is not False and s.at != s.url and origin(s.at) != self.origin:
                    s.code = False                  # sent on to another site
            elif s is self.last and self.waiting:
                self.last, self.waiting = None, 0
                self.web.answer(None if s.code is False else self.on_text(s.code))

    def inside(self, url):
        """The data of an address that has them in itself or is that of a blob; None: neither."""
        if url[:5] == "data:":
            return inside_address(url)[:MAX_SCRIPT]
        if url[:5] == "blob:":
            return self.on_blobdata(url) or b""
        return None

    def fetched(self, number, wrong, *answer):
        if number:
            self.call("fetched", number, wrong, *answer)
        elif self.waiting:
            self.waiting = 0
            self.web.answer(None if wrong else self.at_once(*answer))
