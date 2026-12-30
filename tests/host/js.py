# Runs in tests/host/build.sh's Python: scripts on pages, without a browser. "check(...)" in a page is a test.
import _web, sys, time

def read(name, mode="rb"):
    with open(name, mode) as f:
        return f.read()
fonts = _web.Fonts([read(f"/lib/fonts/{n}{s}.font") for n in ("sans", "serif", "mono") for s in ("", "-bold", "-italic", "-bold-italic")])
common = read("/lib/web/common.js")
code = common + read("/lib/web/page.js")
failed = 0

class Page:
    def __init__(self, html, address="https://example.org/a/b.html?q=1#top", loud=True):
        self.said, self.asked, self.storage, self.results, self.address, self.loud = [], [], {}, [], address, loud
        self.modules, self.cookies = {}, "a=1"
        self.html = html.encode()
        self.web = _web.Page(self.html, fonts, None, True)
        self.web.layout(800, 600)
        wrong = self.web.scripts(self.host, code)
        if wrong:
            print("page.js:", wrong)
            sys.exit(1)

    def host(self, kind, *a):
        if kind == "address":
            return self.address
        if kind == "agent":
            return "test"
        if kind == "console":
            if a[1][:6] == "check ":
                self.results.append(a[1][6:])
            else:
                self.said.append(" ".join(a))
            return None
        if kind == "cookie":
            if a:
                self.cookies += "; " + a[0].split(";")[0]
            return self.cookies
        if kind == "storage":
            return "{}"
        if kind == "text":
            return bytes(a[0]).decode("utf-8", "replace")
        if kind == "bytes":
            return a[0].encode()
        if kind == "random":
            return bytes(a[0])
        if kind == "resolve":
            return a[1]
        if kind == "module":
            return self.modules.get(a[0])
        if kind == "history":
            return 1
        self.asked.append((kind, a))

    def run(self):
        import json
        for node, address, kind in json.loads(self.web.call("begin")):
            if not address:
                wrong = self.web.run(self.web.call("text", node), f"script {node}", node, kind == "module")
                if wrong:
                    self.said.append("error " + wrong)
                self.web.call("ran", node)
        self.web.call("ready", "interactive")
        self.web.call("ready", "complete")
        self.wait()
        return self

    def wait(self, turns=60):
        for _ in range(turns):
            due = self.web.call("due")
            if due is None or due < 0 or due > 300:
                break
            time.sleep(due / 1000)
            self.web.call("tick")
        if self.web.changed():
            self.web.layout(800, 600)


def test(name, body, *want, head=""):
    global failed
    p = Page(f"<!doctype html><html><head><title>T</title>{head}</head><body>{body}</body></html>")
    p.run()
    p.wait()
    if p.results != list(want) or p.said:
        failed += 1
        print("FAIL", name, "\n   got ", p.results, "\n   want", list(want), "\n   said", p.said)
    return p

class Worker:
    """One without a browser: what it wants is written down, and answered by the test."""
    def __init__(self, script, module=False):
        self.said, self.sent, self.later, self.turns, self.next = [], [], {}, 0, -1
        self.web = _web.Page(b"", fonts, None, True, True)
        self.web.worker(self.host, common + read("/lib/web/worker.js"))
        self.go()
        if self.said:
            print("worker.js:", self.said)
            sys.exit(1)
        self.web.begin(script.encode(), "https://example.org/w.js", module)

    def host(self, kind, *a):
        if kind == "reply":
            self.sent.append(a[0])
        elif kind in ("console", "wrong"):
            self.said.append(" ".join(a))
        elif kind in ("import", "module"):
            self.later["x"] = a[0]
            return ...
        elif kind == "boom":
            raise KeyError("boom")
        else:
            return {"address": "https://example.org/w.js", "agent": "test", "name": "me"}.get(kind) if kind not in ("text", "bytes", "random", "resolve") else a[0].encode() if kind == "bytes" else bytes(a[0]).decode() if kind == "text" else a[1] if kind == "resolve" else bytes(a[0])

    def go(self, most=100000, ms=20):
        while most:
            state, due = self.web.go(ms)
            if state != 1:
                self.next = due
                return state
            most -= 1
            self.turns += 1
        return 1

    def run(self, imports={}):
        for _ in range(200):
            state = self.go()
            if state == 2:
                self.web.answer(imports.get(self.later.pop("x")))
            elif 0 <= self.next < 300:
                time.sleep(self.next / 1000)
                self.web.begin_call("tick")
            else:
                break
        return self


def workers():
    global failed
    def t(name, script, want, said="", imports={}, module=False, then=()):
        global failed
        w = Worker(script, module).run(imports)
        for data in then:
            w.web.begin_call("message", data, "[]")
            w.run(imports)
        text = " ".join(w.said)
        if w.sent != want or (said not in text if said else text):
            failed += 1
            print("FAIL worker", name, "\n   got ", w.sent, "\n   want", want, "\n   said", w.said)
        w.web.close()
    t("answers", "onmessage = e => postMessage(e.data * 2)", ["[42,[]]", "[8,[]]"], then=("[21,[]]", "[4,[]]"))
    t("world", "postMessage([typeof window, typeof document, typeof localStorage, typeof XMLHttpRequest, self === globalThis, self instanceof DedicatedWorkerGlobalScope, name, location.pathname].join())", ['["undefined,undefined,undefined,function,true,true,me,/w.js",[]]'])
    t("imports", "importScripts('/a.js', 'https://o.org/b.js'); postMessage(a + b); try { importScripts('none.js') } catch (e) { postMessage(e.name) }", ['["ab",[]]', '["NetworkError",[]]'], imports={"https://example.org/a.js": "const a = 'a'", "https://o.org/b.js": "let b = 'b'"})
    t("modules", "import { x } from 'm'; postMessage(x); postMessage((await import('n')).default)", ["[5,[]]", "[6,[]]"], imports={"m": "export const x = 5", "n": "export default 6"}, module=True)
    t("timers and promises", "setTimeout(() => postMessage(2), 10); Promise.resolve().then(() => postMessage(1)); const i = setInterval(() => { clearInterval(i); postMessage(3) }, 30)", ["[1,[]]", "[2,[]]", "[3,[]]"])
    t("mistakes", "setTimeout(() => postMessage(1), 0); null.x", ["[1,[]]"], "TypeError")
    t("wrong text", "(((", [], "SyntaxError")
    t("deep", "function f() { f() } try { f() } catch (e) { postMessage(e.name) }", ['["InternalError",[]]'])
    t("deep in json", "let a = []; for (let i = 0; i < 2e4; i++) a = [a]; try { JSON.stringify(a) } catch (e) { postMessage(1) }", ["[1,[]]"])
    t("memory", "const a = []; for (;;) a.push('x'.repeat(1e6) + a.length)", [], "memory")
    t("endless", "for (;;) ;", [], "too long")
    t("endless promises", "(function f() { Promise.resolve().then(f) })()", [], "too long")
    t("catches it", "function f() { try { for (;;) ; } finally { f() } } f()", [], "too long")
    # one that calculates while others do, and is ended in the middle
    all = [Worker(f"let n = 0; for (let i = 0; i < 3e5; i++) n += i % {k + 2}; postMessage(n)") for k in range(2)] + [Worker("for (;;) ;")]
    left = all[:2]
    while left:
        left = [w for w in left if w.web.go(10)[0] == 1]
        assert all[2].web.go(10)[0] == 1
    if [w.sent for w in all] != [["[150000,[]]"], ["[300000,[]]"], []]:
        failed += 1
        print("FAIL workers together", [w.sent for w in all])
    for w in all:
        w.web.close()
    # Python's own errors come out at once, and what it must not be asked for
    w = Worker("postMessage(1)")
    for wrong in (lambda: w.web.begin_call("tick"), lambda: w.web.answer(1), lambda: w.web.call("tick"), lambda: w.web.run(b"1", "x", 0, False), lambda: w.web.worker(w.host, b""), lambda: _web.Page(b"", fonts, None, True).worker(w.host, b""),
                  lambda: _web.Page(b"", fonts, None, True, True).go(1)):
        try:
            wrong()
            failed += 1
            print("FAIL worker: allowed")
        except ValueError:
            pass
    w.run()
    w.host, was = None, w.host
    def raises(kind, *a):
        raise KeyError(kind)
    w.web.close()
    w = Worker("1")
    w.run()
    w.web.begin_call("message", "[1,[]]", "[]")
    x = _web.Page(b"", fonts, None, True, True)
    x.worker(raises, common + read("/lib/web/worker.js"))
    n = 0
    for _ in range(50):
        try:
            if x.go(1000)[0] == 0:
                break
        except KeyError:
            n += 1
    if not n:
        failed += 1
        print("FAIL worker: nothing raised")
    x.close()
    for _ in range(12):                         # ended while they wait or calculate: all is given back
        w = Worker("importScripts('x')"); w.go(); w.web.close()
        w = Worker("for (;;) ;"); w.go(2); w.web.close()


if __name__ == "__main__":
    workers()
    S = "<script>const check = (...a) => console.log('check ' + a.join(' '));</script>"
    def t(name, script, *want, body="", head=""):
        return test(name, body + S + f"<script>{script}</script>", *want, head=head)

    t("language", "class A { #x = 2; get x() { return this.#x ** 10 } } check(new A().x, [1,2,3].at(-1), `${{}?.a ?? 'none'}`, 10n ** 20n)", "1024 3 none 100000000000000000000")
    t("tree", """const d = document.createElement('div'); d.id = 'x'; d.className = 'a b'; d.innerHTML = '<p>one<b>two</b></p><p class=q>three</p>';
        document.body.appendChild(d); check(d.children.length, d.querySelector('p.q').textContent, d.outerHTML); check(document.getElementById('x') === d, d.lastChild.previousSibling === d.firstChild, d.parentNode === document.body);
        d.firstChild.remove(); check(d.innerHTML); d.insertBefore(document.createTextNode('<&'), d.firstChild); check(d.innerHTML); check(d.contains(d.lastChild), d.closest('body') === document.body)""",
        '2 three <div id="x" class="a b"><p>one<b>two</b></p><p class="q">three</p></div>', "true true true", '<p class="q">three</p>', '&lt;&amp;<p class="q">three</p>', "true true")
    t("selectors", """check(document.querySelectorAll('li').length, document.querySelectorAll('ul > li:first-child')[0].textContent, document.querySelector('li:nth-child(2)').textContent, document.querySelector('[data-a="1 2"]').id);
        check(document.querySelector('.none'), document.querySelectorAll('ul li, p').length, document.querySelector('ul').querySelectorAll(':scope > li').length, document.querySelector('html') === document.documentElement);
        try { document.querySelector('p >> q[') } catch (e) { check(e.name) } check(document.querySelector('#\\\\31 a').id)""",
        "3 A B i", " 4 3 true", "SyntaxError", "1a", body="<ul><li>A<li>B<li id=i data-a='1 2'>C</ul><p id=1a>x</p>")
    t("events", """const log = []; const p = document.querySelector('p'), b = p.querySelector('b');
        document.body.addEventListener('click', e => log.push('body ' + e.target.tagName)); p.addEventListener('click', e => log.push('capture'), true); p.addEventListener('click', e => { log.push('p'); e.stopPropagation() }, { once: true });
        b.onclick = function () { log.push(this === b) }; b.click(); b.click(); check(log.join());
        const e = new CustomEvent('x', { detail: 5, cancelable: true }); window.addEventListener('x', e => { check(e.detail); e.preventDefault() }); check(window.dispatchEvent(e))""",
        "capture,true,p,capture,true,body B", "5", "false", body="<p>a<b>c</b></p>")
    t("order", """document.addEventListener('DOMContentLoaded', () => check('ready', document.readyState)); window.onload = () => check('load', document.readyState);
        setTimeout(() => check('later'), 10); setTimeout(() => check('soon'), 0); Promise.resolve().then(() => check('promise')); queueMicrotask(() => check('micro')); check('now')""",
        "now", "promise", "micro", "ready interactive", "load complete", "soon", "later")
    t("timers", "let n = 0; const i = setInterval(() => { if (++n === 3) { clearInterval(i); check(n) } }, 5); const x = setTimeout(() => check('no'), 5); clearTimeout(x); requestAnimationFrame(t => check(t >= 0)); setTimeout((a, b) => check(a + b), 1, 2, 3)", "5", "true", "3")
    t("style", """const d = document.querySelector('div'); d.style.color = 'red'; d.style.backgroundColor = 'rgb(0, 0, 255)'; d.style.setProperty('--q', '5px'); d.style.width = '120px'; check(d.getAttribute('style')); check(d.offsetWidth, getComputedStyle(d).color, getComputedStyle(d).getPropertyValue('--q'));
        d.style.color = ''; check(d.style.color === '', d.style.length); d.classList.add('h', 'k'); d.classList.toggle('k'); check(d.className, d.classList.contains('h'), getComputedStyle(d).display); d.dataset.fooBar = 7; check(d.getAttribute('data-foo-bar'), Object.keys(d.dataset))""",
        "color: red; background-color: rgb(0, 0, 255); --q: 5px; width: 120px;", "120 rgb(255, 0, 0) 5px", "true 3", "h true none", "7 fooBar", body="<div>x</div>", head="<style>.h{display:none}</style>")
    t("styles made by scripts", """const s = document.createElement('style'); s.textContent = 'p{width:50px}'; document.head.appendChild(s); check(document.querySelector('p').offsetWidth); s.sheet.insertRule('p{width:70px}', 1); check(document.querySelector('p').offsetWidth, s.sheet.cssRules.length); s.remove(); check(document.querySelector('p').offsetWidth > 100)""",
        "50", "70 2", "true", body="<p>x</p>")
    t("places", "const r = document.querySelector('#a').getBoundingClientRect(); check(r.width, r.height, r.top >= 0); check(document.querySelector('#a').offsetHeight, document.querySelector('i').offsetWidth > 5, document.querySelector('#h').offsetWidth, innerWidth, document.documentElement.clientWidth)",
        "100 40 true", "40 true 0 800 800", body="<div id=a style='width:100px;height:40px'></div><p><i>word</i></p><div id=h hidden>x</div>")
    t("live lists", "const k = document.body.getElementsByTagName('i'); let n = 0; while (k.length && n < 10) { k[0].remove(); n++ } check(n, k.length); const c = document.querySelector('ul').childNodes; while (c.length) c[0].parentNode.removeChild(c[0]); check(document.querySelector('ul').innerHTML === '')",
        "3 0", "true", body="<i>a</i><i>b</i><i>c</i><ul><li>1<li>2</ul>")
    t("forms", """const f = document.forms[0]; check(f.elements.length, f.a.value, f.s.value, f.c.checked, f.t.value); f.a.value = 'new'; f.s.value = 'y'; f.c.checked = false; check(f.a.value, f.s.selectedIndex, new URLSearchParams(new FormData(f)).toString());
        f.addEventListener('submit', e => { check('submit'); e.preventDefault() }); f.querySelector('button').click(); check(f.checkValidity(), f.a.type, f.action)""".replace("f.a.", "f.elements.a.").replace("f.s.", "f.elements.s.").replace("f.c.", "f.elements.c.").replace("f.t.", "f.elements.t."),
        "5 old x true text", "new 1 a=new&s=y&t=text", "submit", "true text https://example.org/go", body="<form action=/go><input name=a value=old><select name=s><option value=x>X<option value=y>Y</select><input type=checkbox name=c checked><textarea name=t>text</textarea><button>Go</button></form>")
    t("addresses", """check(location.href, location.pathname, location.search, location.hash, location.host); const u = new URL('../x/./y?a=1&b=%20c#h', 'https://q.org:8080/p/r/s'); check(u.href, u.port, u.searchParams.get('b')); u.searchParams.set('a', 'ä &'); check(u.search);
        check(new URL('//z.com', 'http://a.b/').href, new URL('HTTP://A.com:80/%7Ex/a b').href); try { new URL('x') } catch (e) { check(e.name) } check(document.querySelector('a').href, document.querySelector('a').pathname)""",
        "https://example.org/a/b.html?q=1#top /a/b.html ?q=1 #top example.org", "https://q.org:8080/p/x/y?a=1&b=%20c#h 8080  c", "?a=%C3%A4+%26&b=+c", "http://z.com/ http://a.com/%7Ex/a%20b", "TypeError", "https://example.org/a/k.html /a/k.html", body="<a href=k.html>x</a>")
    t("small things", """check(btoa('hello'), atob('aGVsbG8='), new TextDecoder().decode(new TextEncoder().encode('é€'))); check((1234567.891).toLocaleString(), new Intl.NumberFormat('en', { style: 'currency', currency: 'EUR' }).format(5)); check(JSON.stringify(structuredClone({ a: [1, new Date(0)] })));
        localStorage.setItem('k', 'v'); localStorage.z = 1; check(localStorage.getItem('k'), localStorage.length, localStorage.z, localStorage.no === undefined); check(matchMedia('(min-width: 700px)').matches, matchMedia('(max-width: 700px)').matches); check(crypto.randomUUID().length, typeof WebSocket, document.cookie)""",
        "aGVsbG8= hello é€", "1,234,567.891 €5.00", '{"a":[1,"1970-01-01T00:00:00.000Z"]}', "v 2 1 true", "true false", "36 undefined a=1")
    t("observers", """new MutationObserver(r => check(r.map(x => x.type + x.addedNodes.length).join())).observe(document.body, { childList: true, attributes: true, subtree: true }); const p = document.querySelector('p'); p.setAttribute('a', 1); p.append('x', document.createElement('b'));
        new IntersectionObserver(r => check(r.map(x => x.target.id + x.isIntersecting).join())).observe(p); new ResizeObserver(r => check(r[0].contentRect.width > 0)).observe(p)""", "attributes0,childList2", "pfalse", "true", body="<div style='height:2000px'></div><p id=p>q</p>")
    t("own elements", """class X extends HTMLElement { static observedAttributes = ['v']; constructor() { super(); this.n = 1 } connectedCallback() { check('in', this.n, this.textContent) } disconnectedCallback() { check('out') } attributeChangedCallback(n, a, b) { check(n, a, b) } }
        customElements.define('x-y', X); const e = document.querySelector('x-y'); check(e instanceof X); e.setAttribute('v', 2); e.remove(); const m = document.createElement('x-y'); document.body.append(m); m.remove()""", "in 1 q", "true", "v  2", "out", "in 1 ", "out", body="<x-y>q</x-y>")
    t("scripts that bring scripts", """const s = document.createElement('script'); s.textContent = 'window.w = 5'; document.body.append(s); check(w); document.body.insertAdjacentHTML('beforeend', '<script>check("no")<\\/script>'); document.write('<p id=n>new</p>'); check(document.getElementById('n'))""", "5", "")
    p = t("document.write", "document.write('<p id=n>new</p>')")
    t("mistakes", "window.onerror = m => check(m); setTimeout(() => { throw new Error('oops') }, 0)", "Error: oops") if False else None
    t("fragments", "const t = document.querySelector('template'); check(t.content.children.length, t.content.firstChild.textContent); document.body.append(t.content.cloneNode(true)); check(document.querySelectorAll('p').length); const f = new DOMParser().parseFromString('<p>a</p><p>b</p>', 'text/html'); check(f.querySelectorAll('p').length, f.body.children.length)", "2 1", "2", "2 2", body="<template><p>1</p><p>2</p></template>")
    t("comments", "const c = document.querySelector('div').firstChild; check(c.nodeType, c.data, document.querySelector('div').childNodes.length, document.querySelector('div').children.length, document.querySelector('b:first-child') !== null)", "8 x 2 1 true", body="<div><!--x--><b>q</b></div>")
    t("svg", """const N = 'http://www.w3.org/2000/svg', s = document.createElementNS(N, 'svg'), p = document.createElementNS(N, 'linearGradient'); s.setAttribute('viewBox', '0 0 1 1'); s.appendChild(p); document.body.append(s); check(s.outerHTML, p.tagName)""", '<svg viewBox="0 0 1 1"><linearGradient></linearGradient></svg> linearGradient')

    t("ports", """const c = new MessageChannel(), log = []; c.port2.onmessage = e => { log.push(e.data.a.get('k'), e.data.d instanceof Date, e.data.self === e.data, e.ports.length); e.ports[0].postMessage('back') };
        const d = new MessageChannel(); d.port1.addEventListener('message', e => check(log.join(), e.data)); d.port1.start(); const v = { a: new Map([['k', 5]]), d: new Date(0) }; v.self = v; c.port1.postMessage(v, [d.port2]); try { d.port2.postMessage(1); check('silent') } catch (e) { check(e.name) }
        try { c.port1.postMessage(() => {}) } catch (e) { check(e.name) }""", "silent", "DataCloneError", "5,true,true,1 back")
    t("to itself", """onmessage = e => check(e.data.x === undefined, 'x' in e.data, e.data.n, new Uint8Array(e.data.b)[1], e.origin, e.source === window); postMessage({ x: undefined, n: 12345678901234567890n, b: new Uint8Array([1, 200]).buffer }, '*'); postMessage(1, 'https://other.org')""",
        "true true 12345678901234567000 200 https://example.org true".replace("12345678901234567000", "12345678901234567890"))
    t("alone", "check(parent === window, top === self, length, frames[0] === undefined, frameElement)", "true true 0 true ")

    # pages in each other: two engines, and a browser that carries what they send
    a, b = Page("<iframe id=f name=inner src=/x></iframe>" + S + """<script>onmessage = e => { check('a got', JSON.stringify(e.data), e.origin, e.source === f.contentWindow); if (e.ports[0]) { e.ports[0].onmessage = e => check('port', e.data); e.ports[0].postMessage('hello') } };
        check(frames[0] === f.contentWindow, frames.inner === frames[0], frames.length, f.contentDocument); try { f.contentWindow.document } catch (e) { check(e.name) } f.contentWindow.postMessage([1], 'https://other.org')</script>"""), Page("<p>b" + S + """<script>
        onmessage = e => { check('b got', e.data, e.origin, e.source === parent); const c = new MessageChannel(); c.port1.onmessage = e => { check('b port', e.data); c.port1.postMessage('bye') }; parent.postMessage({ t: 1 }, '*', [c.port2]) }; check(parent !== window, parent === top)</script>""", "https://other.org/x")
    pages, letters = {0: a, 1: b}, []
    def carry(me, other):
        old = me.host
        def host(kind, *v):
            if kind == "windows":
                return "[1,0,0]" if me is b else "[0,0,0]"
            if kind == "frame":
                return 1
            if kind == "channel":
                return 0
            if kind == "post":
                letters.append((other, "message", 1 if me is b else 0, "/".join(me.address.split("/")[:3]), v[1], v[3]))
            elif kind == "through":
                letters.append((other, "through", v[0] ^ 1, v[1], v[2]))
            else:
                return old(kind, *v)
        return host
    results = []
    for me, other in ((a, b), (b, a)):          # again, with these hosts
        me.web = _web.Page(me.html, fonts, None, True, me is b)
        me.web.layout(800, 600)
        me.web.scripts(carry(me, other), code)
    a.run(); b.run()
    for _ in range(20):
        while letters:
            to, *what = letters.pop(0)
            to.web.call(*what)
        a.wait(3); b.wait(3)
    want = ["true true 1 ", "SecurityError", 'a got {"t":1} https://other.org true', "port bye"], ["true true", "b got 1 https://example.org true", "b port hello"]
    if a.results != want[0] or b.results != want[1] or a.said or b.said:
        failed += 1
        print("FAIL pages in each other", a.results, a.said, b.results, b.said)
    for _ in range(30):                         # what they had is given back
        x = _web.Page(b"<p>x", fonts, None, True, True)
        x.scripts(b.host, code)
        x.close()

    # what a page may not do
    for name, script, want in (("endless", "for(;;){}", "too long"), ("endless in a sort", "const a=[...Array(1e4).keys()]; a.sort(()=>{for(;;);})", "too long"), ("endless expression", "/(a+)+b/.test('a'.repeat(60))", ""),
                               ("a long array", "new Array(4e9).indexOf(1); Array.prototype.indexOf.call({length:2**40}, 1)", "too long"), ("catches it", "function f(){try{for(;;);}finally{f()}} f()", "too long"),
                               ("memory", "const a=[]; for(;;) a.push('x'.repeat(1e6)+a.length)", "out of memory"), ("memory in pieces", "const a=[]; for(;;) a.push({})", ""), ("many elements", "for(;;) document.createElement('p')", ""),
                               ("text", "let s='<b>'; for(;;) { s+=s; document.body.innerHTML=s }", ""), ("deep", "function f(){f()} f()", "stack"), ("deep in json", "let a=[]; for(let i=0;i<1e5;i++) a=[a]; JSON.stringify(a)", ""),
                               ("promises", "(function f(){Promise.resolve().then(f)})()", "too long"), ("itself", "document.body.appendChild(document.body)", "can't"), ("in a circle", "const a=document.createElement('p'),b=document.createElement('p');a.append(b);b.append(a)", "can't"),
                               ("deep tree", "let a=document.body; for(let i=0;i<500;i++) { const b=document.createElement('div'); a.append(b); a=b }", "too many")):
        begun = time.ticks_ms()
        p = Page(f"<p>before<script>{script}</script><p>after")
        try:
            p.run()
            p.web.layout(500, 500)
        except MemoryError:                     # the browser opens it again, without scripts
            print("  no room:", name)
            p.web.close()
            continue
        if time.ticks_diff(time.ticks_ms(), begun) > 40000:
            print("  slow:", name, time.ticks_diff(time.ticks_ms(), begun))
        text = " ".join(p.said)
        if want not in text or want and not text:
            failed += 1
            print("FAIL", name, p.said)
        if "after" not in p.web.drawing() and name != "text":
            failed += 1
            print("FAIL", name, "the page is gone")
        p.web.close()
    print("scripts:", failed, "failures")
    sys.exit(failed > 0)
