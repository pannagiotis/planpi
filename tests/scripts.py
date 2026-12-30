"""JavaScript in the browser: off unless the site is trusted, what it can do there, and what it can't."""
import http.server, json, re, sys, time

import browser as B
from network import serve
from smoke import VM, check

asked = []                                      # (server, method, path, headers, body)
JS, JSON = "text/javascript", "application/json"
MANY = "<ul>" + "<li>line" * 60 + "</ul>"
PAGES = {
    "/": """<title>One</title><p id=a>without<noscript> <b>no scripts</b></noscript><script>document.getElementById('a').textContent = 'changed by a script'</script>""",
    "/click": """<p id=n>0 times</p><button id=b>More</button> <a href="/other" id=l>Link that stays</a> <a href="/other">Link that goes</a> <div onclick="this.textContent='div was clicked'">a plain div</div>
        <a href="javascript:void(document.title='from a link', document.getElementById('n').textContent='javascript link')">Old link</a>
        <script>let n = 0; b.onclick = () => { document.getElementById('n').textContent = ++n + ' times' }; document.getElementById('l').addEventListener('click', e => { e.preventDefault(); e.target.textContent = 'it stayed' })</script>""",
    "/order": """<p id=o>order:</p><script>const add = s => { document.getElementById('o').textContent += ' ' + s }; addEventListener('load', () => add('load')); document.addEventListener('DOMContentLoaded', () => add('content'))</script>
        <script defer src=/js/defer></script><script type=module>import { word } from './js/module'; add(word); add(import.meta.url.endsWith('/order'))</script><script src=/js/first></script><script>add('second')</script><script src=/js/none onerror="add('missing')"></script>
        <script>const s = document.createElement('script'); s.src = '/js/added'; s.onload = () => add('onload'); document.head.append(s)</script>""",
    "/timer": "<p id=t>0</p><script>let n = 0; const i = setInterval(() => { t.textContent = ++n; if (n === 5) { clearInterval(i); t.textContent = 'five' } }, 100)</script>",
    "/fetch": """<p id=f>waiting</p><p id=x>waiting</p><p id=s></p><script>
        const show = (id, t) => { document.getElementById(id).textContent = t };
        (async () => { const a = await fetch('/data', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Own': 'yes', Cookie: 'evil=1', Host: 'evil' }, body: JSON.stringify({ q: 'ä' }) }); const j = await a.json(); show('f', a.status + ' ' + j.name + ' ' + a.headers.get('content-type') + ' ' + a.headers.get('set-cookie')) })();
        const r = new XMLHttpRequest(); r.open('GET', '/text'); r.onload = () => show('x', r.status + ' ' + r.responseText); r.send();
        const q = new XMLHttpRequest(); q.open('GET', '/text', false); q.send(); show('s', 'at once: ' + q.responseText)</script>""",
    "/others": """<p id=a>a</p><p id=b>b</p><p id=c>c</p><script>const get = (u, id) => fetch(u, { credentials: 'include' }).then(r => r.text()).then(t => { document.getElementById(id).textContent = id + ' read ' + t }, e => { document.getElementById(id).textContent = id + ' refused' });
        get('OTHER/closed', 'a'); get('OTHER/open', 'b'); get('http://127.0.0.1:1/x', 'c')</script>""",
    "/cookie": """<p id=c></p><script>document.cookie = 'mine=1'; document.cookie = 'hidden=stolen'; document.cookie = 'x=1; domain=com'; document.getElementById('c').textContent = 'cookies: ' + document.cookie</script>""",
    "/store": "<p id=c></p><script>localStorage.n = (+localStorage.n || 0) + 1; document.getElementById('c').textContent = 'visit ' + localStorage.n</script>",
    "/form": """<form action=/posted method=post><input name=who value=old> <select name=s><option>red<option>blue</select><button>Send it</button></form><p id=m>nothing yet</p><script>const f = document.forms[0], m = document.getElementById('m');
        f.who.addEventListener('input', () => { m.textContent = 'typed: ' + f.who.value }); f.addEventListener('submit', e => { if (f.who.value !== 'good') { e.preventDefault(); m.textContent = 'not good: ' + f.who.value; f.who.value = 'good' } })</script>""",
    "/submit": "<form action=/posted method=post><input type=hidden name=who value=submit><button name=b value=1>Send</button></form><script>document.forms[0].submit()</script>",
    "/request": "<form action=/posted method=post><input type=hidden name=who value=request><button name=b value=1>Send</button></form><script>document.forms[0].requestSubmit()</script>",
    "/history": """<p id=h>start</p><button onclick="history.pushState({ n: 1 }, '', '/history/one'); show()">Push</button><p><a href="#there">Hash</a></p><script>const show = () => { document.getElementById('h').textContent = location.pathname + location.hash + ' ' + JSON.stringify(history.state) }; onpopstate = show</script>""",
    "/go": "<p>on the way<script>location.href = '/other'</script>",
    "/round": "<p>round<script>setTimeout(() => location.reload(), 10)</script>",
    "/dialog": "<p id=d>no answer</p><script>onload = () => { document.getElementById('d').textContent = 'answer ' + confirm('Are you\\nsure?') }</script>",
    "/dialogs": "<p>shown<script>for (let i = 0; i < 50; i++) alert('again ' + i); document.body.append(' after them')</script>",
    "/endless": "<p id=e>shown</p><script>for (;;) ;</script><script>e.textContent = 'the next one ran'</script>",
    "/heavy": """<p>shown <a href="/other">Leave</a></p><script>for (;;) ;</script><script>for (;;) ;</script><script>for (;;) ;</script><script>document.body.append('a fourth one')</script><script>addEventListener('click', e => e.preventDefault())</script>""",
    "/forever": "<p>shown<script>(function f() { for (let i = 0; i < 1e9; i++); setTimeout(f, 0) })()</script>",
    "/memory": "<p>shown<script>const a = []; for (;;) a.push(new Array(1000).fill(a.length))</script>",
    "/nodes": "<p>shown<script>for (;;) document.body.append(document.createElement('p'), 'some text to show')</script>",
    "/styles": """<style>.on{color:#ff0000}</style><p id=p>text</p><script>p.classList.add('on'); const s = document.createElement('style'); s.textContent = '#p{font-size:40px}'; document.head.append(s); const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = '/css'; l.onload = () => { p.textContent = 'styled ' + getComputedStyle(p).marginLeft }; document.head.append(l)</script>""",
    "/lazy": MANY + "<img id=i width=20 height=20><p>below<script>new IntersectionObserver(r => { if (r[0].isIntersecting) i.src = '/red.png' }).observe(i); addEventListener('scroll', () => { document.title = 'scrolled ' + (scrollY > 0) })</script>",
    "/app": """<div id=root></div><script>
        const h = (t, p, ...c) => { const e = document.createElement(t); for (const k in p) k.startsWith('on') ? e.addEventListener(k.slice(2), p[k]) : e.setAttribute(k, p[k]); e.append(...c); return e };
        const items = ['milk']; const draw = () => root.replaceChildren(h('h1', {}, 'List of ' + items.length), h('ul', {}, ...items.map((x, i) => h('li', {}, x + ' ', h('a', { href: '#', onclick: e => { e.preventDefault(); items.splice(i, 1); draw() } }, 'remove-' + x)))), h('button', { onclick: () => { items.push('bread' + items.length); draw() } }, 'Add')); draw()</script>""",
    "/other": "<title>Other</title><p>the other page<script>document.body.append(' ran')</script>",
    "/steal": """<p id=s>nothing</p><script>const out = []; for (const f of [() => new Function('return process')(), () => require('fs'), () => open('file:///secret'), () => { location.href = 'file:///secret' }, () => fetch('file:///secret')]) { try { out.push(typeof f()) } catch (e) { out.push(e.name) } }
        const r = new XMLHttpRequest(); r.open('GET', 'file:///secret'); r.onloadend = () => { document.getElementById('s').textContent = 'got: ' + r.status + r.responseText }; r.send(); fetch('file:///secret').catch(() => {})</script>""",
}
FILES = {
    "/js/first": (JS, "add('first')"), "/js/defer": (JS, "add('defer')"), "/js/module": (JS, "export const word = 'module'"), "/js/added": (JS, "add('added')"), "/text": ("text/plain", "plain text"), "/css": ("text/css", "#p{margin-left:33px}"),
    "/open": ("text/plain", "open words"), "/closed": ("text/plain", "closed words"),
}


def site(name):
    class Site(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def answer(self, body, status=200, kind="text/html; charset=utf-8", headers=()):
            self.send_response(status)
            for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), *headers):
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def do_GET(self, body=b""):
            asked.append((name, self.command, self.path, dict(self.headers), body))
            path = self.path.partition("?")[0]
            if path == "/red.png":
                self.answer(B.png(20, 20, (255, 0, 0)), kind="image/png")
            elif path == "/data":
                self.answer(json.dumps({"name": "Αθήνα"}).encode(), kind=JSON, headers=[("Set-Cookie", "fromdata=1")])
            elif path == "/posted":
                self.answer(b"<p>posted " + body)
            elif path in FILES:
                kind, text = FILES[path]
                self.answer(text.encode(), kind=kind, headers=[("Access-Control-Allow-Origin", "*")] if path == "/open" else ())
            elif path in PAGES or path == "/history/one":
                self.answer(PAGES.get(path, PAGES["/history"]).replace("OTHER", self.server.other).encode(), headers=[("Set-Cookie", "hidden=secret; HttpOnly"), ("Set-Cookie", "seen=yes")] if path == "/cookie" else ())
            else:
                self.answer(b"<p>not here", 404)

        def do_POST(self):
            self.do_GET(self.rfile.read(int(self.headers["Content-Length"])))
    return Site


def scripts(kernel):
    vm = VM(kernel, "128M")
    try:
        use(vm)
    finally:
        vm.close()


def use(vm):
    ours, others = serve(site("ours")), serve(site("others"))
    http.server.HTTPServer.other = f"http://10.0.2.2:{others}"
    address, other = f"http://10.0.2.2:{ours}", f"http://10.0.2.2:{others}"
    vm.put("/go.py", "import sys\nfrom window import change\nimport planpi\nchange('/windows/Browser/address', sys.argv[1])\n"
           "planpi.append('/windows/Browser/events', 'enter address\\n')\n")
    vm.put("/tell.py", "import sys, planpi\nplanpi.append(f'/windows/{sys.argv[1]}/events', ' '.join(sys.argv[2:]) + '\\n')\n")
    vm.run("write /secret do not show")
    vm.run("desktop")
    vm.put("/limits/apps/browser.py", "read: /lib /home/browser\nwrite: /home/browser\nadd: /home/downloads\nown: /windows\nnetwork: yes\nmemory: 96\n")
    vm.run("/apps/browser.py start &")
    time.sleep(2)
    b = B.Browser(vm, address)
    m = b.mouse
    said = lambda: vm.run("cat /windows/Browser/console")

    def until(pattern, what=None, timeout=20):
        end = time.time() + timeout
        while not re.search(pattern, text := (what or b.page)()):
            if time.time() > end:
                break
            time.sleep(0.4)
        return text

    def shows(title, path, pattern, timeout=20):
        b.go(path)
        text = until(pattern, timeout=timeout)
        check("scripts: " + title, re.search(pattern, text), text + said() + vm.run("ps"))
        return text

    text = b.go("/")
    check("scripts: off at first", "without no scripts" in text and "JS: off" in b.part("scripts/") and "changed" not in text, text)
    for path in ("/click", "/go", "/endless"):
        text = b.go(path)
    check("scripts: none run on a page of any other site", "shown" in text and "File" not in text and not any(p.startswith("/js/") for _, _, p, *_ in asked), text)
    b.go("/")
    button = (11 + 1000 - 346 + 31, 40 + 24 + 19)
    m.click(*button)
    question = until("Allow", lambda: vm.run("cat '/windows/JavaScript/a text/contents'"))
    check("scripts: the browser asks before it allows them", f"10.0.2.2:{ours}" in question and "NOT ENCRYPTED" in question and "changed" not in b.page(), question)
    vm.run("/tell.py JavaScript click Cancel")
    time.sleep(1)
    check("scripts: still off after Cancel", "JavaScript" not in vm.run("ls /windows") and "JS: off" in b.part("scripts/") and "changed" not in b.page() and "10.0" not in vm.run("ls /home/browser/javascript"), b.page())
    m.click(*button)
    until("Allow", lambda: vm.run("cat '/windows/JavaScript/a text/contents'"))
    vm.run("/tell.py JavaScript click Allow")
    text = until("changed by")
    check("scripts: on for the site when the user allows it", "changed by a script" in text and "no scripts" not in text and "JS: on" in b.part("scripts/"), text + said())
    check("scripts: a trusted site is a file", f"10.0.2.2:{ours}" in vm.run("ls /home/browser/javascript"), vm.run("ls /home/browser/javascript"))
    text = b.go(other + "/")
    check("scripts: and off for all the others", "without no scripts" in text and "JS: off" in b.part("scripts/"), text)

    vm.run(f"cp /home/browser/javascript/10.0.2.2:{ours} /kept")
    vm.run(f"write /home/browser/javascript/10.0.2.2:{ours} unencrypted: no")
    text = b.go("/")
    check("scripts: a site trusted when it was encrypted isn't when it is not", "without no scripts" in text and "JS: off" in b.part("scripts/"), text)
    vm.run(f"cp /kept /home/browser/javascript/10.0.2.2:{ours}")

    text = shows("in the order of the page", "/order", "onload")
    line = re.search("order:.*", text)[0]
    check("scripts: files, modules, missing ones, added ones", line.startswith("order: first second missing") and all(w in line for w in (" module true", " defer", " content", " added onload", " load")) and line.index("defer") < line.index("content"), text + said())
    b.go("/click")
    m.click(*b.find("More")); m.click(*b.find("More"))
    text = until("2 times")
    check("scripts: clicks", "2 times" in text, text + said())
    m.click(*b.find("Link that stays"))
    check("scripts: a click that a script handles itself", "it stayed" in until("it stayed"), b.page())
    m.click(*b.find("a plain div"))
    check("scripts: a click on something plain", "div was clicked" in until("div was"), b.page())
    m.click(*b.find("Old link"))
    check("scripts: a javascript: link", "javascript link" in until("javascript link"), b.page())
    m.click(*b.find("Link that goes"))
    check("scripts: other links go on as before", re.search(r"the other page\s+ran", until(r"the other page\s+ran")), b.page())
    shows("a timer goes on by itself", "/timer", "five")
    text = shows("getting data", "/fetch", r"(?s)200 Αθήνα application/json null.*200 plain text.*at once: plain text")
    one = next(a for a in asked if a[2] == "/data")
    check("scripts: what is sent", one[1] == "POST" and json.loads(one[4]) == {"q": "ä"} and one[3].get("X-Own") == "yes" and "evil" not in str(one[3]), str(one))
    text = shows("another site only if that allows it", "/others", r"(?s)a refused.*b read open words.*c refused")
    check("scripts: no cookies for another site", all("Cookie" not in h and h["Origin"] == address for n, _, p, h, _ in asked if n == "others" and p in ("/open", "/closed")), str(asked[-3:]))
    text = shows("cookies, but not those only for the server", "/cookie", "cookies: .*mine=1")
    b.go("/other")
    cookies = asked[-1][3].get("Cookie", "")
    check("scripts: the server's own cookies stay as they are", "secret" not in text and "stolen" not in text and "seen=yes" in text and "hidden=secret" in cookies and "mine=1" in cookies and "stolen" not in cookies and "x=1" not in cookies, text + cookies)
    b.go("/store")
    shows("storage", "/store", "visit 2")
    vm.run(f"cp /home/browser/javascript/10.0.2.2:{ours} /home/browser/javascript/10.0.2.2:{others}")
    check("scripts: storage of another site", "visit 1" in (b.go(other + "/store"), until("visit"))[1], b.page())
    vm.run(f"rm /home/browser/javascript/10.0.2.2:{others}")

    b.go("/form")
    x, y, name = b.field()
    m.click(x, y)
    vm.keys("end", "1", "2")
    check("scripts: typing", "typed: old12" in until("typed: old12"), b.page() + said())
    m.click(*b.find("Send"))
    text = until("not good")
    check("scripts: a form is looked at first", "not good: old12" in text and b.part(f"page/{name}/").rstrip().endswith("good"), text + b.part(f"page/{name}/"))
    m.click(*b.find("Send"))
    check("scripts: and then sent", "posted who=good&s=red" in until("posted"), b.page())
    b.go("/history")
    m.click(*b.find("Push"))
    text = until('one {"n":1}')
    check("scripts: a new address without loading", 'history/one {"n":1}' in text and "/history/one" in b.part("address/"), text)
    m.click(27, 83)
    check("scripts: and back", "/history null" in until("/history null"), b.page() + b.part("address/"))
    shows("a form that a script sends", "/submit", r"posted who=submit(?!&)")
    shows("and one that it asks to send", "/request", r"posted who=request(?!&)")
    shows("going to another page", "/go", r"the other page\s+ran")
    b.go("/round")
    text = until("stopped", lambda: b.part("status/"), 40)
    check("scripts: no going round without end", "stopped" in text, text)
    b.go("/styles")
    text = until("styled")
    line = next((l for l in b.drawn("text") if l[5].startswith("styled")), None)
    check("scripts: styles", line and line[2] == "400" and line[4] == "#ff0000" and "styled 33px" in line[5], text + str(line) + said())
    b.go("/app")
    m.click(*b.find("Add")); until("List of 2"); m.click(*b.find("Add")); until("List of 3")
    m.click(*b.find("remove-milk"))
    text = until("List of 2")
    check("scripts: a page made only by its script", "List of 2" in text and "bread1" in text and "bread2" in text and "milk" not in text, text + said())
    count = len([a for a in asked if a[2] == "/red.png"])
    b.go("/lazy")
    time.sleep(1)
    before = len([a for a in asked if a[2] == "/red.png"])
    m.move(500, 400)
    for _ in range(4):
        vm.keys("pgdn")
    time.sleep(3)
    check("scripts: pictures that come when they are seen", before == count and len([a for a in asked if a[2] == "/red.png"]) == count + 1, vm.run("cat /windows/Browser/page/events") + b.part("")[:300] + said())

    vm.run("/go.py " + address + "/dialog")
    text = until("sure", lambda: vm.run("cat /windows/10.*/*text/contents") + vm.run("ls /windows"))
    name = f"10.0.2.2:{ours} says"
    check("scripts: a question says who asks", name in text, text)
    vm.run(f"/tell.py '{name}' click OK")
    check("scripts: and gets its answer", "answer true" in until("answer true"), b.page() + said())
    vm.run("/go.py " + address + "/dialogs")
    for i in range(3):
        until("again", lambda: vm.run(f"cat '/windows/{name}/a text/contents'"))
        vm.run(f"/tell.py '{name}' click OK")
        time.sleep(0.7)
    check("scripts: only three windows, then no more", "after them" in until("after them"), b.page() + vm.run("ls /windows"))

    text = shows("nothing outside of the page", "/steal", "got: 0")
    check("scripts: no files", "do not show" not in text, text)
    begun = time.time()
    vm.run("/go.py " + address + "/endless")
    text = until("next one", timeout=60)
    check("scripts: one that never ends is ended", "the next one ran" in text and "too long" in said(), text + said())
    vm.run("/go.py " + address + "/endless")
    time.sleep(3)
    m.click(78 + 11 + 34, 83)
    text = b.ready(8)
    check("scripts: Stop ends it at once", "shown" in text and "topped" in b.part("status/"), text + b.part("status/"))
    m.click(*b.find("shown"))
    vm.run("/go.py " + address + "/heavy")
    until("no more scripts", said, 150)
    text = b.ready(20)
    check("scripts: none after three that never end", "fourth" not in text and "stopped" in b.part("status/"), text + said() + b.part("status/"))
    m.click(*b.find("Leave"))
    check("scripts: the links of that page work without them", "the other page" in until("the other page"), b.page())
    vm.run("/go.py " + address + "/forever")
    time.sleep(2)
    vm.keys("esc")
    text = b.ready(8)
    check("scripts: Esc, too", "shown" in text, text)
    for name in "memory", "nodes":
        vm.run("/go.py " + address + "/" + name)
        time.sleep(1)
        text = b.ready(150)
        alive = vm.run("ps")
        check(f"scripts: one that takes all {name}", "shown" in text and re.search("user +browser", alive), text + alive + said())
    shows("the browser goes on after that", "/timer", "five")
    b.go("/")
    m.click(*button)
    text = until("no scripts")
    check("scripts: off again with the same button", "without no scripts" in text and "JS: off" in b.part("scripts/") and f"10.0.2.2:{ours}" not in vm.run("ls /home/browser/javascript"), text)


if __name__ == "__main__":
    scripts(sys.argv[1])
