"""Web Workers in the browser: what they can do, that the page goes on meanwhile, and what they can't."""
import http.server, re, sys, time

import browser as B
from network import serve
from smoke import VM, check

asked = []
JS = "text/javascript"
SHOW = "const show = t => document.body.append(' ' + t, document.createElement('br')); "
PAGES = {
    "/basic": f"<p>basic<script>{SHOW} const w = new Worker('/js/double', {{ name: 'twin' }}); w.onmessage = e => show(JSON.stringify(e.data) + (e.data.m instanceof Map)); w.postMessage(21); w.postMessage({{ n: 4, m: new Map([[1, 2]]) }})</script>",
    "/blob": f"""<p>blob<script>{SHOW} const u = URL.createObjectURL(new Blob(["importScripts('ORIGIN/js/part'); postMessage(part + ' ' + location.protocol)"], {{ type: 'text/javascript' }})); const w = new Worker(u); URL.revokeObjectURL(u); w.onmessage = e => show('got ' + e.data);
        const d = new Worker('data:text/javascript,postMessage(origin)'); d.onmessage = e => show('data ' + e.data); const v = URL.createObjectURL(new Blob(['words'])); fetch(v).then(r => r.text()).then(t => show('fetched ' + t)); fetch(u).catch(() => show('revoked'))</script>""",
    "/picture": f"<p>picture<script>{SHOW} fetch('/red.png').then(r => r.blob()).then(b => {{ const i = new Image(); i.src = URL.createObjectURL(b); document.body.append(i) }})</script>",
    "/module": f"<p>module<script>{SHOW} new Worker('/js/main', {{ type: 'module' }}).onmessage = e => show('module ' + e.data)</script>",
    "/net": f"<p>net<script>{SHOW} const w = new Worker('/js/net'); w.onmessage = e => show(e.data); w.postMessage('OTHER')</script>",
    "/port": f"""<p>port<script>{SHOW} const w = new Worker('/js/port'), c = new MessageChannel(); c.port1.onmessage = e => {{ show('port ' + e.data); if (e.data === 'one') c.port1.postMessage('two') }}; w.postMessage('here', [c.port2])</script>""",
    "/long": f"""<p>long <span id=n>0</span> <button id=b>Press</button><script>{SHOW} let n = 0; const w = new Worker('/js/endless'); setInterval(() => {{ document.getElementById('n').textContent = 'n' + ++n }}, 200); b.onclick = () => show('pressed'); const q = new Worker('/js/sum'); q.onmessage = e => show('sum ' + e.data)</script>""",
    "/ends": f"<p>ends<script>{SHOW} const w = new Worker('/js/endless'); setTimeout(() => {{ w.terminate(); show('ended') }}, 300); const c = new Worker('/js/closes'); c.onmessage = e => show('said ' + e.data)</script>",
    "/wrong": f"""<p>wrong<script>{SHOW} new Worker('/js/none').onerror = e => show('missing ' + e.type + ' ' + e.message); new Worker('/js/mistake').onerror = e => show('mistake ' + e.message); new Worker('/js/syntax').onerror = e => show('syntax ' + e.message);
        for (const u of ['OTHER/js/double', 'file:///secret', 'ftp://x/y']) try {{ new Worker(u); show('allowed') }} catch (e) {{ show(e.name) }} new Worker('/js/away').onerror = e => show('away ' + e.type)</script>""",
    "/many": f"<p>many<script>{SHOW} let ok = 0, no = 0; for (let i = 0; i < 20; i++) {{ const w = new Worker('/js/double'); w.onmessage = () => ok++; w.onerror = () => no++; w.postMessage(1) }} setTimeout(() => show('ok ' + ok + ' no ' + no), 9000)</script>",
    "/hungry": f"<p>hungry<script>{SHOW} new Worker('/js/hungry').onerror = e => show('hungry ' + e.message)</script>",
    "/empty": f"<p>empty<script>{SHOW} const f = document.createElement('iframe'); f.style.display = 'none'; document.body.append(f); show(f.contentWindow.JSON.stringify([1, typeof f.contentWindow.Array])); const g = document.createElement('iframe'); g.src = '/other'; document.body.append(g); show('full ' + typeof g.contentWindow.JSON)</script>",
    "/deep": f"<p>deep<script>{SHOW} new Worker('/js/deep').onmessage = e => show(e.data)</script>",
    "/flood": f"<p>flood <button id=b>Press</button><script>{SHOW} let n = 0; new Worker('/js/flood').onmessage = () => {{ n++ }}; b.onclick = () => show('pressed ' + (n > 0))</script>",
    "/other": "<title>Other</title><p>the other page",
}
FILES = {
    "/js/double": "onmessage = e => postMessage(typeof e.data === 'number' ? { twice: 2 * e.data, name } : { ...e.data, n: 2 * e.data.n })",
    "/js/part": "const part = 'imported'", "/js/main": "import { word } from './word'; postMessage(word + ' ' + import.meta.url.endsWith('/js/main'))", "/js/word": "export const word = 'imported'",
    "/js/net": """onmessage = async e => { const r = await fetch('/text', { method: 'POST', body: 'x' }); postMessage('fetch ' + r.status + ' ' + await r.text()); const q = new XMLHttpRequest(); q.open('GET', '/text', false); q.send(); postMessage('at once ' + q.responseText);
        q.open('GET', '/text', false); q.responseType = 'arraybuffer'; q.send(); postMessage('bytes ' + new Uint8Array(q.response)[0]);
        for (const u of [e.data + '/closed', 'file:///secret', 'http://127.0.0.1:1/']) await fetch(u).then(r => r.text()).then(t => postMessage('read ' + t), () => postMessage('refused')); postMessage([typeof document, typeof window, typeof localStorage, typeof alert].join()) }""",
    "/js/port": "onmessage = e => { const p = e.ports[0]; p.onmessage = e => p.postMessage('back ' + e.data); p.postMessage('one') }",
    "/js/endless": "for (;;) ;", "/js/sum": "let n = 0; for (let i = 0; i < 1e6; i++) n += i % 2; postMessage(n)", "/js/closes": "postMessage(1); close(); setTimeout(() => postMessage(2), 50)",
    "/js/deep": r"""const tries = { calls() { const f = () => f(); f() }, methods() { const o = { get x() { return this.x } }; o.x }, text() { const o = { toString() { return `${o}` } }; String(o) }, sort() { const f = () => { [2, 1].sort(f); return 0 }; f() },
        json() { let a = []; for (let i = 0; i < 2e4; i++) a = [a]; JSON.stringify(a) }, parse() { JSON.parse('['.repeat(1e5)) }, code() { new Function('('.repeat(1e5)) }, expression() { new RegExp('('.repeat(1e5) + ')'.repeat(1e5)) }, replace() { const f = () => 'a'.replace(/a/, f); f() },
        proxy() { let p = {}; for (let i = 0; i < 1e4; i++) p = new Proxy(p, {}); p.x }, spread() { const f = (...a) => f(...a, 1, 2, 3, 4, 5, 6, 7, 8); f() }, reflect() { const f = () => Reflect.apply(f, null, new Array(500)); f() }, bound() { let f = () => 1; for (let i = 0; i < 1e4; i++) f = f.bind(null); f() } };
        for (const [k, f] of Object.entries(tries)) { let out = 'fine'; try { f() } catch (e) { out = e.name } postMessage(k + ' ' + out) } postMessage('all tried')""",
    "/js/mistake": "null.x", "/js/syntax": "(((", "/js/hungry": "const a = []; for (;;) a.push('x'.repeat(1e6) + a.length)", "/js/flood": "const s = 'x'.repeat(1e4); for (;;) postMessage(s)", "/js/away": "",
}


class Site(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    other = ""

    def log_message(self, *args):
        pass

    def answer(self, body, status=200, kind="text/html; charset=utf-8", more=()):
        self.send_response(status)
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), *more):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        asked.append((self.command, self.path))
        own = "http://" + self.headers["Host"]
        if self.path == "/red.png":
            self.answer(B.png(20, 20, (255, 0, 0)), kind="image/png")
        elif self.path == "/js/away":
            self.answer(b"", 302, more=[("Location", Site.other + "/js/double")])
        elif self.path in ("/text", "/closed"):
            self.answer(b"plain", kind="text/plain")
        elif self.path in FILES:
            self.answer(FILES[self.path].encode(), kind=JS)
        elif self.path in PAGES:
            self.answer(PAGES[self.path].replace("ORIGIN", own).replace("OTHER", Site.other).encode())
        else:
            self.answer(b"<p>nothing", 404)

    do_POST = do_GET


def workers(kernel):
    vm = VM(kernel, "128M")
    try:
        use(vm)
    finally:
        vm.close()


def use(vm):
    ours, others = serve(Site), serve(Site)
    address, Site.other = f"http://10.0.2.2:{ours}", f"http://10.0.2.2:{others}"
    vm.put("/go.py", "import sys\nfrom window import change\nimport planpi\nchange('/windows/Browser/address', sys.argv[1])\n"
           "planpi.append('/windows/Browser/events', 'enter address\\n')\n")
    vm.run("write /secret do not show")
    vm.run("desktop")
    vm.put("/limits/apps/browser.py", "read: /lib /home/browser\nwrite: /home/browser\nadd: /home/downloads\nown: /windows\nnetwork: yes\nmemory: 96\n")
    vm.run("mkdir -p /home/browser/javascript")
    vm.run("/apps/browser.py start &")
    time.sleep(2)
    b = B.Browser(vm, address)
    said = lambda: vm.run("cat /windows/Browser/console")

    def until(pattern, what=None, timeout=40):
        end = time.time() + timeout
        while not re.search(pattern, text := (what or b.page)()):
            if time.time() > end:
                break
            time.sleep(0.4)
        return text

    def shows(title, path, *patterns, timeout=40):
        b.go(path)
        for p in patterns:
            text = until(p, timeout=timeout)
            check(f"workers: {title}: {p}", re.search(p, text), text + said() + vm.run("ps"))
        return text

    text = b.go("/basic")
    time.sleep(1)
    check("workers: none on a page of any other site", "basic" in text and ("GET", "/js/double") not in asked, text)
    vm.run(f"write /home/browser/javascript/10.0.2.2:{ours} unencrypted: yes")
    shows("messages", "/basic", r'"twice":42,"name":"twin"}false', r'"n":8,"m":{}}true')
    shows("from a blob", "/blob", "got imported blob:", "data null", "fetched words", "revoked")
    b.go("/picture")
    drawn = until(r"(?m)^picture \d+ \d+ 20 20 ", lambda: b.part("page/"))
    check("workers: a picture from a blob", re.search(r"(?m)^picture \d+ \d+ 20 20 ", drawn), drawn + said())
    shows("modules", "/module", "module imported true")
    text = shows("the network", "/net", "fetch 200 plain", "at once plain", "bytes 112", "(?s)refused.*refused.*refused", "undefined,undefined,undefined,undefined")
    check("workers: nothing of other sites or files", "read" not in text and "show" not in text, text)
    shows("ports", "/port", "port one", "port back two")

    b.go("/long")
    text = until("sum 500000", timeout=90)
    check("workers: two calculate at the same time", "sum 500000" in text, text + said())
    n = lambda: int((re.search(r"n(\d+)", b.page()) or [0, 0])[1])
    first = n()
    time.sleep(4)
    second = n()
    check("workers: the page goes on while one never ends", second >= first + 5, f"{first} {second}" + said())
    b.mouse.click(*b.find("Press"))
    check("workers: and takes clicks", "pressed" in until("pressed", timeout=10), b.page() + said())
    text = b.go("/other")
    check("workers: they end with their page", "the other page" in text, text)
    b.go("/long")
    until(r"n[1-9]")
    b.go("/long")
    b.mouse.click(78 + 34 + 11, 40 + 24 + 19)       # Reload, or Stop
    text = shows("ended by the page or by themselves", "/ends", "ended", "said 1")
    time.sleep(1)
    check("workers: nothing after close()", "said 2" not in b.page(), b.page())
    text = shows("mistakes", "/wrong", "missing error undefined", "mistake TypeError", "syntax SyntaxError", "(?s)SecurityError.*SecurityError.*SecurityError", "away error")
    check("workers: scripts of other sites and files", "allowed" not in text, text)
    shows("not too many", "/many", "ok 6 no 14", timeout=60)
    shows("not too much memory", "/hungry", "hungry .*memory", timeout=60)
    text = shows("everything too deep", "/deep", "all tried", timeout=90)
    check("workers: the stack is watched", all(re.search(rf"(?m)^{k} \w*Error", text) for k in ("calls", "methods", "text", "sort", "parse", "code", "replace", "spread", "reflect")), text + said())
    shows("an empty page inside has the language", "/empty", r'\[1,"function"\]', "full undefined")
    b.go("/flood")
    time.sleep(5)
    b.mouse.click(*b.find("Press"))
    check("workers: one that never stops talking", "pressed true" in until("pressed", timeout=20), b.page() + said() + vm.run("ps"))
    text = b.go("/other")
    check("workers: the browser is still well", "the other page" in text, text + vm.run("ps"))


if __name__ == "__main__":
    workers(sys.argv[1])
    print("all passed")
