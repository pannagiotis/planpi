"""JavaScript on the pages of trusted sites, and only there: what such a script may ask of the browser.

A site is trusted if there is a file with its name in /home/browser/javascript. The scripts run inside of the page
(src/python/webjs.c) and all they want from outside goes through host() here, which believes nothing they say:
they reach http and https servers under the rules for other sites, the cookies and the storage of their own site,
the history of this window and the fields of their page. They never reach files, the clipboard or other windows.
"""
import json
import os
import re
import time
from urllib.parse import urljoin, urlsplit

import planpi
from web.fetch import Stopped, origin
from web.html import to_utf8
from window import dialog

TRUSTED = "/home/browser/javascript"
MAX_SCRIPTS, MAX_SCRIPT, MAX_CODE = 150, 3 << 20, 6 << 20      # how many, bytes in one, in all
MAX_ANSWER, MAX_WAITING, MAX_STORED = 6 << 20, 100, 1 << 20
MAX_LETTERS, MAX_LETTER, MAX_PORTS = 500, 2 << 20, 400      # what waits for a page from others, characters in one; ends of channels
MAX_BLOBS, MAX_BLOB = 200, 8 << 20                  # those with an address: how many, bytes in all
MAX_SAID = 32 << 10                                 # characters in the file "console"
OWN_HEADERS = ("host", "cookie", "cookie2", "origin", "referer", "user-agent", "connection", "content-length", "transfer-encoding", "te", "trailer",
               "upgrade", "via", "keep-alive", "expect", "date", "dnt", "accept-encoding", "accept-charset", "set-cookie", "proxy-authorization")
_token = re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]+$")
_code = {}
_stored = {}                                        # (kind, origin): {name: value}, until the browser closes


def site(url):
    """The name that is trusted: the server, without www. and with its port if that is a special one."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not re.match(r"[a-z0-9_\[:][a-z0-9_.:\[\]-]*$", host):
        return ""
    if host[:4] == "www." and "." in host[4:]:
        host = host[4:]
    return host + (f":{parts.port}" if parts.port and parts.port != (443 if parts.scheme == "https" else 80) else "")


def trusted(url):
    """Pages that aren't encrypted only if the file says so: anybody on the way could put scripts into them."""
    name = site(url)
    try:
        with open(f"{TRUSTED}/{name}") as f:
            return bool(name) and (url[:6].lower() == "https:" or "\nunencrypted: yes" in "\n" + f.read(2000))
    except (OSError, ValueError):
        return False


def trust(url, yes):
    name = site(url)
    if yes:
        os.makedirs(TRUSTED, exist_ok=True)
        with open(f"{TRUSTED}/{name}", "w") as f:
            f.write(f"Pages of {name} may run JavaScript. Without this file they may not.\nunencrypted: {'no' if url[:6].lower() == 'https:' else 'yes'}\n")
    elif os.path.exists(f"{TRUSTED}/{name}"):
        os.remove(f"{TRUSTED}/{name}")


def code(what="page"):
    """What makes the world of scripts: that of a page or of a worker."""
    if what not in _code:
        with open("/lib/web/common.js", "rb") as f, open(f"/lib/web/{what}.js", "rb") as g:
            _code[what] = f.read() + g.read()
    return _code[what]


class Script:
    def __init__(self, node, url, kind):
        self.node, self.url, self.kind = node, url, kind    # kind: "", "defer", "async" or "module"
        self.code = None                            # bytes; False: it can't be had
        self.asked = False
        self.at = url                               # where it came from in the end


class Scripts:
    """Those of one page."""

    def __init__(self, view):
        self.v, self.b, self.web, self.url = view, view.b, view.web, view.url      # v: the page, b: the browser
        self.origin = view.origin                   # "null": of a page that belongs to nobody
        self.inbox, self.heavy = [], 0              # what other pages have sent: (function of page.js, ...); how many characters
        self.scripts = None                         # not begun yet
        self.wanted = []                            # what fetch() asked for: (number, url, method, body, headers, cookies)
        self.asked = {}                             # number: the same, once it is on its way
        self.state = "loading"
        self.stopped = False                        # the user pressed Stop
        self.count = self.size = self.stored = 0
        self.mistakes = self.said = 0
        self.values = {}                            # what scripts put into fields
        self.typed = None                           # the field that the user is changing
        self.ran = False                            # since the browser said that it is done
        self.workers, self.last_worker = {}, 0      # number: web.workers.Worker
        self.answer = None                          # what the last request came back with that the script waited for

    # ---- into the page ----
    def do(self, f, *args):
        """Runs something of the page. Meanwhile only Esc and Stop interrupt it."""
        b = self.b
        was, b.quiet, b.scripting = b.quiet, True, True
        try:
            return f(*args)
        finally:
            b.quiet, b.scripting = was, False

    def call(self, what, *args):
        if self.scripts is None:
            return None
        return self.do(self.web.call, what, *args)

    def begin(self):
        self.scripts = []
        wrong = self.do(self.web.scripts, self.host, code())
        if wrong:
            self.say("error", wrong)
            self.stopped = True
            return
        self.scripts = [Script(*s) for s in json.loads(self.call("begin") or "[]")]
        self.count = len(self.scripts)

    def run(self, s):
        self.ran = True
        if s.code is None and not s.url:
            s.code = (self.call("text", s.node) or "").encode()
        if s.code:
            wrong = self.do(self.web.run, s.code, s.url or self.url, s.node, s.kind == "module")
            if wrong:
                self.say("error", wrong)
                self.call("failed", wrong.split("\n")[0])
            self.call("ran", s.node)
        s_ok = s.code is not False
        s.code = None
        if s.url:
            self.call("loaded", s.node, s_ok)

    def next(self):
        """The script whose turn it is, or None: they run in the order of the page, but async ones when they are there."""
        for kinds in ("",), ("defer", "module"):
            for s in self.scripts:
                if s.kind in kinds:
                    if s.code is not None or not s.url:
                        return s
                    if s.kind != "async":
                        return next((a for a in self.scripts if a.kind == "async" and a.code is not None), None)
        return next((a for a in self.scripts if a.code is not None or not a.url), None)

    def settled(self):
        return self.stopped or self.state == "complete" and not self.scripts and not self.wanted and not any(w.wants() for w in self.workers.values())

    def turn(self):
        """Goes on with whatever there is to do, but not for long. Returns whether there is more at once."""
        if self.stopped:
            return False
        if self.scripts is None:
            self.begin()
        begun = time.ticks_ms()
        while not self.stopped and (not self.b.todo or self.v is not self.b) and not self.b.stop:
            self.ask()
            s = self.next()
            if s:
                if self.v is self.b:
                    self.b.status("Running the scripts of the page...")
                self.scripts.remove(s)
                self.run(s)
            elif self.state == "loading" and not any(s.kind != "async" for s in self.scripts):
                self.state = "interactive"
                self.call("ready", self.state)
            elif self.state == "interactive" and not self.scripts:
                self.state = "complete"
                self.call("ready", self.state)
                if self.v.parent:
                    self.b.todo.append((self.v.parent, "came", self.v.node))
            elif self.inbox:
                letter = self.inbox.pop(0)
                self.heavy -= len(letter[-2] or "")
                self.call(*letter)
            elif self.due() == 0:
                self.call("tick")
            else:
                return False
            if time.ticks_diff(time.ticks_ms(), begun) > 400:
                return True
        return False

    def due(self):
        """ms until a timer of the page, or -1."""
        if self.stopped or self.scripts is None:
            return -1
        due = 0 if self.inbox else self.call("due")
        return -1 if due is None else due

    def turn_workers(self):
        """A moment for each. Whether the page or the browser has something to do now."""
        more = False
        for worker in list(self.workers.values()):
            more |= worker.turn(max(20, 60 // len(self.workers)))
        return more

    def workers_due(self):
        return min((d for d in (w.due() for w in self.workers.values()) if d >= 0), default=-1)

    def stop(self):
        """For good."""
        self.stopped = True
        for worker in list(self.workers.values()):
            worker.end()

    def user(self):
        """The user did something: what comes now isn't the page's own idea."""
        self.b.dialogs = 0
        for view in self.b.everyone():
            view.automatic = 0

    # ---- from the network ----
    def ask(self):
        b = self.b
        for s in self.scripts:
            if s.url and not s.asked and not b.busy(s.url):
                s.asked = True
                data = b.kept.get(s.url)
                if data is not None:
                    s.code = data
                elif self.size > MAX_CODE or not self.allowed(s.url) or not self.v.ask("script", s, s.url, "*/*"):
                    s.code = False
        while self.wanted and not b.busy(self.wanted[0][1]):
            one = number, url, method, body, headers, cookies = self.wanted.pop(0)
            self.asked[number] = one
            if not self.v.ask("fetch", number, url, "*/*", method, body, self.headers(url, headers, cookies)):
                del self.asked[number]
                self.fetched(number, "no connection")

    def fetched(self, number, wrong, *answer):
        self.call("fetched", number, wrong, *answer)

    def allowed(self, url):
        """Whether something on the page may come from there. The kernel keeps private addresses away from the browser."""
        parts = urlsplit(url)
        return bool(parts.hostname) and not parts.username and (parts.scheme == "https" or parts.scheme == "http" and not self.v.secure)

    def headers(self, url, more, cookies):
        out = dict(more)
        if origin(url) != self.origin:
            out["Origin"] = self.origin
            out.pop("Authorization", None)
        elif cookies:
            line = self.b.fetcher.cookies.get(url, across=self.v.across(url))
            if line:
                out["Cookie"] = line
        return out

    def arrived(self, what, number, url, connection):
        """Something of flying has an answer, or connection is False."""
        fetcher = self.b.fetcher
        if what == "script":
            s = number
            s.code = False
            try:
                answer = connection is not False and fetcher.get(url, limit=MAX_SCRIPT, accept="*/*", page=False, asked=connection)
                if answer and answer.status == 200 and not answer.cut and answer.kind not in ("text/html", "text/css") and self.allowed(answer.url):
                    s.code, s.at = bytes(to_utf8(answer.data, answer.charset)), answer.url
                    self.size += len(s.code)
                    self.b.kept.put(s.url, s.code)
                elif answer:
                    self.say("error", f"{url}: {answer.status} {answer.kind}")
            except Stopped:
                s.code, s.asked = None, False
                raise
            except Exception as e:
                self.say("error", f"{url}: {e}")
            return
        one = self.asked.pop(number, None)
        if one:
            wrong, answer = "no answer", None
            if connection is not False:
                try:
                    wrong, answer = self.get(one, connection)
                except Stopped:
                    self.fetched(number, "stopped")
                    raise
            if wrong:
                self.say("error", f"{url}: {wrong}")
                self.fetched(number, wrong)
            else:
                self.fetched(number, None, *answer)

    def get(self, one, connection=None):
        """(what is wrong, or None; (status, address, headers as JSON, bytes))"""
        number, url, method, body, headers, cookies = one
        try:
            a = self.b.fetcher.get(url, method, body, limit=MAX_ANSWER, accept="*/*", page=False, asked=connection, own=self.origin, more=lambda to: self.headers(to, headers, cookies), across=self.v.across, strict=self.v.secure)
        except Stopped:
            raise
        except Exception as e:
            return str(e) or type(e).__name__, None
        if a.cut:
            return "the answer is too long", None
        show = None
        if origin(a.url) != self.origin:            # another site must say that it may be read from here
            if (a.headers.get("Access-Control-Allow-Origin") or "").strip() not in ("*", self.origin):
                return "that site doesn't allow others to read this", None
            show = [n.strip().lower() for n in (a.headers.get("Access-Control-Expose-Headers") or "").split(",")] + ["content-type", "content-language", "cache-control", "expires", "last-modified", "pragma"]
        out = [(k, v) for k, v in a.headers.items() if k.lower() not in ("set-cookie", "set-cookie2") and (show is None or k.lower() in show or "*" in show)]
        return None, (a.status, a.url, json.dumps(out), bytes(a.data))

    # ---- what scripts ask for ----
    def host(self, kind, *a):
        try:
            return getattr(self, "on_" + kind)(*a)
        except Stopped:
            raise
        except Exception:                           # nonsense of the script, or a file that isn't there any more
            return None

    def say(self, kind, text):
        """What scripts say to those who write them, and their mistakes: a file in the folder of the window."""
        self.mistakes += kind == "error"
        if kind == "error" and ("no more scripts" in text or self.v is not self.b and text.startswith("it took too long")):
            self.stopped = True
        if self.said < MAX_SAID:
            text = f"{kind}: {text[:2000]}\n" if self.v is self.b else f"{kind} in {self.v.name}: {text[:2000]}\n"
            self.said += len(text)
            try:
                with open(self.b.w.folder + "/console", "a") as f:
                    f.write(text)
            except OSError:
                pass

    on_console = say

    def on_address(self):
        return self.url

    def on_base(self):                              # only for pages that have no address of their own
        return self.v.base if self.url[:6] == "about:" else None

    def on_origin(self):
        return self.origin

    def on_name(self):
        return self.v.called

    def on_agent(self):
        return self.b.settings["agent"]

    def on_referrer(self):
        return ""

    def on_cookie(self, line=None):
        cookies, url = self.b.fetcher.cookies, self.v.real if self.v.parent else self.url
        if self.origin == "null":
            return ""
        if line is None:
            return cookies.get(url, True, self.v.across(url))
        cookies.set(url, line, True, self.v.across(url))

    def shelf(self, which):
        """The storage of its site, another one for each site that it is shown inside of."""
        return "local" if which == "local" else "session", self.origin + (" in " + self.b.origin if self.v.across(self.v.real) else "")

    def on_storage(self, which):
        return json.dumps(_stored.get(self.shelf(which), {}) if self.origin != "null" else {})

    def on_store(self, which, name, value):
        if self.origin == "null":
            return True
        kept = _stored.setdefault(self.shelf(which), {})
        if value is None:
            kept.pop(name, None)
        elif sum(len(k) + len(v) for k, v in kept.items() if k != name) + len(name) + len(value) > MAX_STORED or len(_stored) > 40:
            return True
        else:
            kept[name] = value

    def on_text(self, data):
        return str(to_utf8(bytes(data), "utf-8"), "utf-8")

    def on_bytes(self, text):
        return text.encode()

    def on_random(self, n):
        return os.urandom(max(0, min(n, 65536)))

    def on_resolve(self, base, name):
        if "://" in name or name[:1] == "/" or name[:2] == "./" or name[:3] == "../":
            return urljoin(base if "://" in base else self.v.base, name)

    def on_module(self, url):
        self.count += 1
        if self.count > MAX_SCRIPTS or self.size > MAX_CODE or not self.allowed(url):
            return None
        data = self.b.kept.get(url)
        if data is None:
            a = self.b.fetcher.get(url, limit=MAX_SCRIPT, accept="*/*", page=False)
            if a.status != 200 or a.cut or a.kind in ("text/html", "text/css") or not self.allowed(a.url):
                return None
            data = bytes(to_utf8(a.data, a.charset))
            self.b.kept.put(url, data)
        self.size += len(data)
        return str(bytes(data), "utf-8")

    def on_script(self, node, url, module):
        self.count += 1
        if self.count <= MAX_SCRIPTS:
            self.scripts.append(Script(node, url, "module" if module else "async"))

    def request(self, number, url, method, headers, body, cookies):
        if not self.allowed(url):
            return "this address isn't allowed here"
        if not _token.match(method) or len(method) > 16 or method in ("CONNECT", "TRACE", "TRACK"):
            return "this method isn't allowed"
        more, seen = {}, set()
        for name, value in json.loads(headers):
            low = name.lower()
            if not _token.match(name) or any(ord(c) < 32 or ord(c) > 126 for c in value) or low in seen:
                return "this header isn't allowed: " + name[:50]
            seen.add(low)
            if low not in OWN_HEADERS and low[:4] != "sec-" and low[:6] != "proxy-":
                more["-".join(w[:1].upper() + w[1:] for w in low.split("-"))] = value
        if isinstance(body, str):
            body = body.encode()
        if method in ("GET", "HEAD"):
            body = None
        return number, url.partition("#")[0], method, body, more, bool(cookies)

    def on_fetch(self, number, method, url, headers, body, cookies):
        if len(self.wanted) + len(self.asked) >= MAX_WAITING:
            return "too much at once"
        one = self.request(number, url, method, headers, body, cookies)
        if isinstance(one, str):
            return one
        self.wanted.append(one)

    def on_fetchnow(self, method, url, headers, body):
        one = self.request(0, url, method, headers, body, "cookies")
        wrong, answer = (one, None) if isinstance(one, str) else self.get(one)
        if wrong:
            self.say("error", f"{url[:200]}: {wrong}")
            return None
        return self.at_once(*answer)

    def at_once(self, status, at, headers, data):
        self.answer = data
        return json.dumps([status, at, json.loads(headers)]) + "\n" + self.on_text(data)

    def on_answered(self):
        """The bytes of the answer that at_once() has given as text."""
        data, self.answer = self.answer, None
        return data

    # ---- blobs with an address ----
    def on_blob(self, kind, data):
        """Pages of this site, their workers and their pictures can use it until the page is gone."""
        all = self.b.blobs
        if len(all) >= MAX_BLOBS or sum(len(b[3]) for b in all.values()) + len(data) > MAX_BLOB:
            return None
        url = f"blob:{self.origin}/{os.urandom(16).hex()}"
        all[url] = self.v, self.origin, "".join(c for c in kind if " " <= c < "\x7f").lower(), bytes(data)
        return url

    def blob(self, url):
        view, owner, kind, data = self.b.blobs.get(url.partition("#")[0], (None, "", "", None))
        return (kind, data) if owner == self.origin and (owner != "null" or view is self.v or view is self.v.parent) else (None, None)

    def on_blobkind(self, url):
        return self.blob(url)[0]

    def on_blobdata(self, url):
        return self.blob(url)[1]

    def on_unblob(self, url):
        if self.blob(url)[1] is not None:
            del self.b.blobs[url.partition("#")[0]]

    # ---- workers: web/workers.py ----
    def on_worker(self, url, module, name):
        from web.workers import MAX_WORKERS, Worker
        if url[:5] not in ("data:", "blob:") and origin(url) != self.origin:
            return None
        if sum(len(v.scripts.workers) for v in self.b.everyone() if v.scripts) >= MAX_WORKERS:
            return None
        self.last_worker += 1
        w = self.workers[self.last_worker] = Worker(self, url, module, name[:200], self.last_worker)
        w.main.code = w.inside(url)                 # the page may take the address away from its blob at once
        if url[:5] == "blob:" and self.blob(url)[1] is None:
            w.main.code = False
        w.main.asked = w.main.code is not None
        return self.last_worker

    def on_work(self, number, data, ports):
        w = self.workers.get(number)
        if w and len(data) <= MAX_LETTER and self.give(ports, w.v):
            self.bring(w.v, "message", data, ports)

    def on_finish(self, number):
        if number in self.workers:
            self.workers[number].end()

    def later(self, *what):
        """For the browser, when the script has returned."""
        if len(self.b.todo) < 20:
            self.b.todo.append((self.v, *what))

    def on_go(self, url, replace):
        self.later("go", url, replace)

    def on_reload(self):
        self.later("reload")

    def on_back(self, steps):
        self.later("back", steps)

    def on_act(self, node):
        if node >= 0:
            self.later("act", node)

    def on_send(self, form, button):
        self.later("send", form, button if button >= 0 else None)     # -1: form.submit(), without one

    def on_focus(self, node):
        self.later("focus", node)

    def on_scroll(self, y):
        self.later("scroll", y)

    def on_history(self):
        return len(self.b.past)

    def on_push(self, url, state, replace):
        if origin(url) == self.origin and len(url) < 8000 and len(state) < 300000:
            self.v.push(url, state, replace)

    def on_title(self, title):
        if self.v is self.b:
            self.b.w.set(title=" ".join(title.split())[:80] + " - Browser")

    def on_value(self, node, text):
        self.values[node] = text
        if node in self.v.fields:
            self.v.part[f"field{node}"].text = text

    # ---- pages inside of others: they are strangers to each other ----
    def on_windows(self):
        return json.dumps([self.v.ident, self.v.parent.ident if self.v.parent else self.v.ident, self.b.ident])

    def on_frame(self, node):
        frame = self.v.frame_for(node)
        return frame.ident if frame else -1

    def on_around(self, key, what):
        view = self.b.views.get(key)
        if what == "there":
            return view is not None
        if view and what[:3] == "in ":              # its frames, by number or name
            inside, name = sorted(view.frames.values(), key=lambda v: v.number), what[3:]
            view = inside[int(name)] if name.isdigit() and int(name) < len(inside) else next((v for v in inside if v.called == name != ""), None)
            return view.ident if view else -1
        return -1 if not view else len(view.frames) if what == "length" else (view.parent or view).ident

    def on_fill(self, node, html):
        self.later("fill", node, html)

    def on_steer(self, key, url):
        """Another address for a page inside of this one; or for one around it, but that takes a click."""
        view = up = self.b.views.get(key)
        while up and up is not self.v:
            up = up.parent
        if view and view is not self.v and (up or self.v.may_move(view)):
            self.b.todo.append((view, "go", url, True))

    def give(self, ports, to):
        """The ends of channels that go with something that is sent. Whether they were this page's to give."""
        ends = json.loads(ports)
        if len(ends) > 20 or any(self.b.ports.get(end) is not self.v for end in ends):
            return False
        for end in ends:
            self.b.ports[end], self.b.lent[end] = to, self.v
        return True

    def bring(self, to, what, *letter):             # letter: ..., the data, the ports
        js = to and to.scripts
        if js and not js.stopped and len(js.inbox) < MAX_LETTERS and js.heavy < 2 * MAX_LETTER:
            js.heavy += len(letter[-2] or "")
            js.inbox.append((what, *letter))

    def on_post(self, key, data, target, ports):
        """postMessage(). Who sends it is said here, and not by the script."""
        to = self.b.views.get(key)
        if to and len(data) <= MAX_LETTER and self.give(ports, to) and (target == "*" or (self.origin if target == "/" else target) == to.origin != "null"):
            self.bring(to, "message", self.v.ident, self.origin, data, ports)

    def on_channel(self):
        if len(self.b.ports) >= MAX_PORTS:
            return None
        n = self.b.next_end
        self.b.next_end += 2                        # n and n + 1 are the ends of one
        self.b.ports[n] = self.b.ports[n + 1] = self.v
        return n

    def on_through(self, end, data, ports):
        to = self.b.ports.get(end ^ 1)
        if to and self.b.ports.get(end) is self.v and len(data) <= MAX_LETTER and self.give(ports, to):
            self.bring(to, "through", end ^ 1, data, ports)

    def on_again(self, end, data, ports):
        """What had come for a port that this page then gave away."""
        to = self.b.ports.get(end)
        if to and self.b.lent.get(end) is self.v and len(data) <= MAX_LETTER and self.give(ports, to):
            self.bring(to, "through", end, data, ports)

    def talk(self, text, buttons, field=None):
        """A window of the page; not without end, and it says who asks."""
        self.b.dialogs += 1
        if self.b.dialogs > 3:
            return None
        lines = [line[i:i + 70] for line in text[:1200].split("\n") for i in range(0, max(len(line), 1), 70)]
        return dialog(f"{(site(self.v.real if self.v.parent else self.url) or 'A page inside of this one')[:40]} says", "\n".join(lines[:15]) or " ", buttons, field)

    def on_alert(self, text):
        self.talk(text, ("OK",))

    def on_confirm(self, text):
        return self.talk(text, ("OK", "Cancel")) == "OK"

    def on_prompt(self, text, value):
        return self.talk(text, ("OK", "Cancel"), value[:200])
