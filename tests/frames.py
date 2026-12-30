"""Pages inside of others (<iframe>) in the browser: how they look and what they do, and what they and the page around them can't do to each other."""
import http.server, os, re, sys, time

import browser as B
from network import serve
from smoke import VM, check

FAR = "http://10.0.2.100"                       # another site: the same computer under another address, see frames()
asked = []                                      # (server, path, headers, body)
SAY = "const say = s => { const p = document.createElement('p'); p.textContent = s; document.body.append(p) };"
PAGES = {
    "/": """<title>Around</title><p>above</p><iframe src="/in" name=one width=300 height=100></iframe><p>below <a href="/other" target=one>Into it</a> <a href="/plain">Whole</a></p><iframe srcdoc="<p>written <b>here</b> <a href=/plain>Go</a>" width=200 height=60></iframe>
        <iframe src="data:text/html,<p>from an address" width=200 height=60></iframe><iframe src=/in style="display:none"></iframe><iframe width=50 height=40></iframe>""",
    "/in": """<title>Inner</title><body bgcolor=#ddeeff><p>inside <a href="/other">Next</a> <a href="/plain" target=_top>All</a></p><script>document.body.append('script ran')</script>""",
    "/other": "<p>the other one <a href='#end'>Down</a></p><img src=/red.png width=20 height=20>" + "<p>line" * 20 + "<p id=end>the end",
    "/plain": "<title>Plain</title><p>a plain page",
    "/long": "<p>top<br><iframe src=/lines width=400 height=200></iframe>" + "<p>more" * 60,
    "/lines": "<p>line" * 20,
    "/form": "<iframe src=/fields width=400 height=150></iframe>", "/fields": "<form action=/got><input name=q value=x><button>Send</button></form>",
    "/deep": "<p>deep<iframe src=/deep?a width=280 height=200></iframe>", "/many": "<p>many" + "<iframe src=/in width=60 height=30></iframe>" * 40,
    "/refuse": "<iframe src=/deny width=300 height=80></iframe><iframe src=FAR/same width=300 height=80></iframe><iframe src=/same width=300 height=80></iframe><iframe src=FAR/csp width=300 height=80></iframe><iframe src=FAR/csp?ok width=300 height=80></iframe><iframe src=/none width=300 height=80></iframe>",
    "/deny": "<p>secret deny", "/same": "<p>same", "/csp": "<p>csp",
    "/late": "<p>start" + "<p>more" * 100 + "<iframe src=/in?late loading=lazy></iframe>",
    "/set": "<p>set", "/cookies": "<p>cookies: <iframe src=FAR/seen width=300 height=80></iframe><iframe src=/seen width=300 height=80></iframe>", "/seen": "<p>seen",
    # with scripts
    "/talk": "<iframe id=f src=FAR/answer width=300 height=120></iframe><script>" + SAY + """f.onload = () => { say('loaded ' + (f.contentDocument === null)); f.contentWindow.postMessage({ q: [1, new Date(5)] }, 'FAR'); f.contentWindow.postMessage('lost', 'http://elsewhere.org') };
        onmessage = e => { say(`got ${e.data} from ${e.origin} ${e.source === f.contentWindow} ${e.source === frames[0]}`); if (e.ports[0]) { e.ports[0].onmessage = m => say('port says ' + m.data); e.ports[0].postMessage('ping') } }
        try { f.contentWindow.document.body } catch (e) { say('refused ' + e.name) }</script>""",
    "/answer": "<p>answers</p><script>" + SAY + """onmessage = e => { say(`asked ${e.data.q ? e.data.q[1].getTime() : e.data} by ${e.origin}`); const c = new MessageChannel(); c.port1.onmessage = m => c.port1.postMessage(m.data + ' pong'); parent.postMessage('hello', '*', [c.port2]) };
        try { parent.document.title } catch (e) { say('parent ' + e.name) } try { say('top ' + top.location.href) } catch (e) { say('top ' + e.name) } localStorage.x = 1; say('store ' + (parent !== self) + innerWidth)</script>""",
    "/box": """<iframe sandbox="allow-scripts" src=/boxed width=300 height=150></iframe><iframe sandbox src=/boxed?no width=300 height=80></iframe><script>""" + SAY + "onmessage = e => say('origin ' + e.origin)</script>",
    "/boxed": "<p>boxed <a href=/plain target=_top>Out</a></p><script>" + SAY + "say('ran ' + origin + ' [' + document.cookie + ']'); try { top.location = '/plain' } catch (e) { say(e.name) } parent.postMessage('x', '*'); localStorage.setItem('boxed', 1)</script>",
    "/leave": "<p>stays</p><iframe src=FAR/out width=300 height=80></iframe>", "/out": "<p>out</p><button onclick=\"top.location = '/plain'\">Leave</button><script>top.location = '/plain'</script>",
    "/steer": "<p>s</p><iframe src=/in?first name=first width=300 height=80></iframe><iframe src=FAR/thief width=300 height=80></iframe><iframe src=/friend width=300 height=80></iframe>",
    "/thief": "<p>thief</p><script>parent.frames[0].location = 'http://10.0.2.100/plain'; setTimeout(() => { const a = document.createElement('a'); a.href = '/plain'; a.target = 'first'; document.body.append(a); a.click(); document.body.append(' tried') }, 1500)</script>",
    "/friend": "<p>friend</p><script>setTimeout(() => { parent.frames[0].location = '/other' }, 4000)</script>",
    "/write": "<p>w</p><iframe id=e width=300 height=80></iframe><script>" + SAY + "const d = e.contentDocument; d.open(); d.write('<p>filled by a script'); d.close(); const n = document.createElement('iframe'); n.onload = () => say('new one loaded'); n.src = '/in?new'; document.body.append(n); setTimeout(() => e.style.width = '200px', 1500); setTimeout(() => { n.remove(); say('gone') }, 5000)</script>",
    "/bad": "<p>still here <a href=/plain>Away</a></p><iframe src=FAR/endless width=200 height=80></iframe><iframe src=FAR/hog width=200 height=80></iframe><iframe src=FAR/flood width=200 height=80></iframe><script>let n = 0; onmessage = () => { n++; parent.frames[2].postMessage('y', '*') }; setTimeout(() => document.body.append('main goes on'), 100)</script>",
    "/endless": "<p>endless<script>for (;;) ;</script>", "/hog": "<p>hog<script>const a = []; for (;;) a.push(new Array(1000).fill(a.length))</script>",
    "/flood": "<p>flood<script>onmessage = () => parent.postMessage('z'.repeat(1000), '*'); for (let i = 0; i < 5000; i++) parent.postMessage('x'.repeat(100000), '*')</script>",
}


def site(name):
    class Site(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def do_GET(self):
            asked.append((name, self.path, dict(self.headers)))
            path, _, query = self.path.partition("?")
            status, kind, more = 200, "text/html; charset=utf-8", []
            if path == "/red.png":
                body, kind = B.png(20, 20, (255, 0, 0)), "image/png"
            elif path == "/got":
                body = b"<p>got " + query.encode()
            else:
                status = 200 if path in PAGES else 404
                body = PAGES.get(path, "<p>not here").replace("FAR", FAR).encode()
            if path == "/deny":
                more = [("X-Frame-Options", "DENY")]
            elif path == "/same":
                more = [("X-Frame-Options", "SAMEORIGIN")]
            elif path == "/csp":
                more = [("Content-Security-Policy", "default-src *; frame-ancestors " + (f"'self' {ours}" if query else "'self'")), ("X-Frame-Options", "DENY")]
            elif path in ("/set", "/seen"):
                more = [("Set-Cookie", f"{path[1:]}=1")]
            self.send_response(status)
            for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), *more):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)
    return Site


def frames(kernel):
    global ours
    ours = f"http://10.0.2.2:{serve(site('ours'))}"
    far = serve(site("far"))
    vm = VM(kernel, "160M", extra=["-nic", f"user,model=e1000,guestfwd=tcp:10.0.2.100:80-cmd:nc 127.0.0.1 {far}"])
    try:
        use(vm)
    finally:
        vm.close()


def use(vm):
    vm.put("/go.py", "import sys\nfrom window import change\nimport planpi\nchange('/windows/Browser/address', sys.argv[1])\n"
           "planpi.append('/windows/Browser/events', 'enter address\\n')\n")
    vm.put("/tell.py", "import sys, planpi\nplanpi.append(f'/windows/{sys.argv[1]}/events', ' '.join(sys.argv[2:]) + '\\n')\n")
    vm.run("desktop")
    vm.put("/limits/apps/browser.py", "read: /lib /home/browser\nwrite: /home/browser\nadd: /home/downloads\nown: /windows\nnetwork: yes\nmemory: 96\n")
    vm.run("/apps/browser.py start &")
    time.sleep(2)
    b = B.Browser(vm, ours)
    m = b.mouse
    said = lambda: vm.run("cat /windows/Browser/console") + b.part("status/")

    def names(where="page"):
        return sorted(set(re.findall(r"(?<!/)\b(frame\d+)/", vm.run("ls /windows/Browser/" + where))), key=lambda n: int(n[5:]))

    def words(text):
        return " ".join(line.split(" ", 6)[6] for line in text.replace("\xa0", " ").split("\n") if line.startswith("text ") and line.count(" ") >= 6)

    def frame(name, where="page"):
        """What a page inside shows, and the numbers of its part."""
        text = b.part(f"{where}/{name}/")
        n = {k: int(v) for k, v in re.findall(r"^(x|y|width|height|long|top): (\d+)", text, re.M)}
        return words(text), n, text

    def everything():
        out = [words(b.part("page/"))]
        for name in names():
            out.append(f"{name}: " + frame(name)[0])
        return "\n".join(out)

    def until(pattern, what=everything, timeout=25):
        end = time.time() + timeout
        while not re.search(pattern, text := what(), re.S) and time.time() < end:
            time.sleep(0.4)
        return text

    def shows(title, pattern, what=everything, timeout=25):
        text = until(pattern, what, timeout)
        check("frames: " + title, re.search(pattern, text, re.S), text + "\n" + said() + vm.run("ps"))
        return text

    def spot(name, text):
        """Where a text in a page inside is on the screen, if that isn't scrolled."""
        _, n, all = frame(name)
        for line in all.replace("\xa0", " ").split("\n"):
            if line.startswith("text ") and text in line:
                _, x, y, size, font, _, piece = line.split(" ", 6)
                b.drawn("text")
                before = B.width(piece[:piece.index(text)], font, int(size))
                return b.on_screen(n["x"] + int(x) + before + B.width(text, font, int(size)) / 2, n["y"] + int(y) - 5)
        raise AssertionError(f"no {text!r} in {all}")

    vm.put("/rules.py", """from web.fetch import Cookies, same_site
from web.frame import allows
c, u = Cookies(), 'https://shop.org/'
c.set(u, 'login=1; Secure'); c.set(u, 'wide=1; Secure; SameSite=None'); c.set(u, 'open=1; SameSite=None'); c.set(u, 'lax=1; SameSite=Lax')
print('COOKIES', sorted(c.get(u, across=True).split('; ')), len(c.get(u).split('; ')))
c.set(u, 'evil=1; Secure', across=True); c.set(u, 'login=2; Secure', across=True); c.set(u, 'part=1; Secure; SameSite=None', across=True)
print('SET', 'evil' in c.get(u), 'login=1' in c.get(u), 'part=1' in c.get(u, across=True))
print('SITE', [same_site('https://' + a, 'http://' + b) for a, b in (('www.a.org', 'a.org'), ('x.a.org', 'a.org'), ('a.org', 'b.org'), ('a.co.uk', 'co.uk'), ('com', 'a.com'), ('evila.org.x', 'a.org'), ('xa.org', 'a.org'), ('', ''))])
o = 'https://www.a.org'
print('ALLOWS', [allows(w, o, own) for w, own in (("'self'", o), ("'self'", 'https://b.org'), ("'none'", o), ('*', 'https://b.org'), ('https:', 'x://y'), ('http:', 'x://y'), ('*.a.org', 'https://b.org'), ('a.org', 'https://b.org'), ('www.a.org:8443', 'https://b.org'), ('http://www.a.org', 'https://b.org'), ('https://www.a.org/x', 'https://b.org'))], allows('*', 'null', o))
""")
    out = vm.run("python /rules.py")
    check("frames: cookies that are meant for it", "COOKIES ['wide=1'] 4" in out and "SET False True True" in out, out)
    check("frames: what one site is", "SITE [True, True, False, False, False, False, False, False]" in out, out)
    check("frames: who may show a page", "ALLOWS [True, False, False, True, True, False, True, False, False, True, True] False" in out, out)

    b.go("/")
    text = shows("a page in a page", "above.*below.*: inside Next All.*: written here Go.*: from an address")
    if "SHOTS" in os.environ:
        m.command(f"screendump {os.environ['SHOTS']}/frames.ppm", 1)
    all = names()
    one = frame(all[0])[1]
    check("frames: its place", len(all) == 4 and one["width"] == 300 and one["height"] == 100 and one["y"] > 20, vm.run("ls /windows/Browser/page") + str(one))
    check("frames: no scripts, and the title of the page around", "script ran" not in text and "Around" in b.part(""), text + b.part(""))
    m.click(*spot(all[0], "Next"))
    shows("a link in it stays in it", "above.*below.*the other one.*written")
    shows("pictures in it", "picture", lambda: frame(all[0])[2])
    check("frames: which are files in its folder", "red" in vm.run(f"ls /windows/Browser/page/{all[0]}") or re.search(r"\.ppm|\.png|picture", vm.run(f"ls /windows/Browser/page/{all[0]}")), vm.run(f"ls /windows/Browser/page/{all[0]}"))
    m.click(*spot(all[0], "Down"))
    shows("a # link in it scrolls it", r"top: [1-9]\d*", lambda: frame(all[0])[2])
    m.click(*spot(all[1], "Go"))
    shows("a link in one that the page wrote", "above.*a plain page")
    b.go("/")
    until("inside")
    m.click(*b.find("Into"))
    shows("a link of the page into it", "above.*below.*the other one")
    b.go("/")
    until("inside")
    m.click(*spot(names()[0], "All"))
    shows("a link in it for the whole window", "^a plain page", timeout=15)
    check("frames: they are gone with their page", not names(), vm.run("ls /windows/Browser/page"))
    m.click(27, 83)
    shows("and back", "above.*inside.*written")

    b.go("/long")
    until("line")
    name = names()[0]
    x, y = spot(name, "line")
    m.move(x, y)
    place = frame(name)[1]
    x0, y0 = b.on_screen(place["x"], place["y"])

    def wheel(times, way):
        for _ in range(times):
            m.command(f"mouse_move 0 0 {way}", 0.12)
        time.sleep(1)
        _, _, at = m.pixels()
        cut = lambda x, y, w, h: [at(x + i, y + j) for j in range(h) for i in range(w)]
        return cut(x0 + 2, y0 + 20, 60, 100), cut(x0 + 2, y0 - 25, 60, 22)      # in it, above it

    start = wheel(0, 1)
    down = max(1, -1, key=lambda way: wheel(1, way)[0] != start[0])
    first = wheel(1, down)
    check("frames: the wheel scrolls one", first[0] != start[0] and first[1] == start[1], (first[0] == start[0], first[1] == start[1]))
    check("frames: and at its end the page around it", wheel(20, down)[1] != start[1], "")

    b.go("/form")
    until("frame")
    time.sleep(1)
    name = names()[0]
    field = re.findall(r"\b(field\d+)/", vm.run("ls /windows/Browser/page/" + name))[0]
    text, at = b.part(f"page/{name}/{field}/"), frame(name)[1]
    n = {k: int(v) for k, v in re.findall(r"^(x|y|width|height): (\d+)", text, re.M)}
    m.click(*b.on_screen(at["x"] + n["x"] + n["width"] // 2, at["y"] + n["y"] + n["height"] // 2))
    vm.keys("end", "y", "ret")
    shows("a form in it", "got q=xy")

    b.go("/deep")
    time.sleep(3)
    depth, where = 0, "page"
    while names(where) and depth < 9:
        where, depth = where + "/" + names(where)[0], depth + 1
    check("frames: in each other, but not without end", depth in (3, 4) and len([a for a in asked if a[1] == "/deep?a"]) == 3, f"{depth} {where}")
    b.go("/many")
    time.sleep(3)
    check("frames: only some of very many", 5 <= len([n for n in names() if "inside" in frame(n)[0]]) <= 10, everything())
    b.go("/refuse")
    text = shows("those that sites don't allow", "allow.*allow.*same.*allow.*csp.*not here")
    check("frames: nothing of them is shown", "secret" not in text and text.count("csp") == 1 and text.count("same") == 1, text)
    b.go("/late")
    time.sleep(1)
    check("frames: a lazy one waits", not any(a[1] == "/in?late" for a in asked), str(asked[-3:]))
    b.go(FAR + "/set")
    b.go(FAR + "/seen")
    b.go("/cookies")
    time.sleep(1.5)
    b.go("/cookies")
    until("seen.*seen")
    far = [a[2].get("Cookie") for a in asked if a[0] == "far" and a[1] == "/seen"]
    near = [a[2].get("Cookie") for a in asked if a[0] == "ours" and a[1] == "/seen"]
    check("frames: no cookies for other sites in them", len(far) == 3 and far[0] and far[1] is far[2] is None and near == [None, "seen=1"], f"{far} {near}")

    vm.run("mkdir /home/browser/javascript")
    vm.run(f"write /home/browser/javascript/{ours[7:]} unencrypted: yes")
    before = len(asked)
    b.go("/talk")
    text = shows("without scripts if only the page around may", "refused SecurityError.*loaded true.*: answers$")
    check("frames: and the browser says so", "but not for 10.0.2.100" in b.part("status/"), b.part("status/"))
    button = (11 + 1000 - 346 + 31, 40 + 24 + 19)
    m.click(*button)
    question = until("Allow them", lambda: vm.run("cat '/windows/JavaScript/a text/contents'") + vm.run("cat /windows/JavaScript/*/contents"))
    check("frames: the button asks about them", "10.0.2.100" in question, question)
    vm.run("/tell.py JavaScript click Allow them")
    text = shows("two pages talk to each other", rf"loaded true.*got hello from {FAR} true true.*port says ping pong.*asked 5 by {ours}")
    check("frames: but can't look at each other", "parent SecurityError" in text and "top SecurityError" in text and "store true300" in text and "lost" not in text, text + said())
    b.go("/box")
    text = shows("a sandbox", r"origin null.*ran null \[\].*boxed Out$")
    check("frames: which it can't leave", "boxed" in text and "a plain" not in text, text)
    m.click(*spot(names()[0], "Out"))
    time.sleep(1.5)
    check("frames: also with a click", "boxed" in everything(), everything())
    vm.run("/tell.py Browser click again")
    time.sleep(6)
    b.go("/leave")
    time.sleep(6)
    text = everything()
    check("frames: a script in one doesn't take the window by itself", "stays" in text and "out" in text, text + said())
    where = until("field|button", lambda: vm.run("ls /windows/Browser/page/" + names()[0]))
    m.click(*spot(names()[0], "Leave"))
    shows("but when the user clicks", "^a plain page", timeout=10)
    b.go("/steer")
    text = until("thief.*tried")
    check("frames: a stranger can't replace the one beside it", "inside" in text and "tried" in text and "a plain" not in text, text + said())
    shows("but one of the same site can", "the other one.*thief.*friend")
    b.go("/write")
    shows("one that a script writes, and a new one", "new one loaded.*filled by a script.*inside")
    check("frames: which gets another size", "width: 200" in until("width: 200", lambda: frame(names()[0])[2]), frame(names()[0])[2][:200])
    shows("and is taken away", "gone")
    check("frames: with its folder", len(names()) == 1, vm.run("ls /windows/Browser/page"))
    vm.run("/go.py " + ours + "/bad")
    shows("bad ones don't stop the page around", "still here.*main goes on", timeout=90)
    b.ready(120)
    begun = time.time()
    m.click(*b.find("Away"))
    shows("nor the user", "^a plain page", timeout=20)
    print(f"      left it after {time.time() - begun:.1f} s")
    b.go("/")
    shows("and others go on as before", "above.*inside.*script ran.*written")
    check("frames: no mistakes of the browser", "Traceback" not in vm.run("ps") and "browser" in vm.run("ps"), vm.run("ps"))


if __name__ == "__main__":
    frames(sys.argv[1])
