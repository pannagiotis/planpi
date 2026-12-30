"""The network against servers on this computer: connections, the web, encryption, and what limited programs may not do."""
import hashlib, http.server, os, re, socket, ssl, subprocess, sys, tempfile, threading, time

from smoke import VM, check

BIG = bytes(i * 7 + i // 251 & 255 for i in range(3_000_000))


class Site(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def answer(self, body, status=200, kind="text/plain", **headers):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        if self.path == "/big":
            self.answer(BIG)
        elif self.path == "/moved":
            self.answer(b"", 302, Location="/hello?after=1")
        elif self.path == "/chunks":
            self.send_response(200)
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for part in b"first ", b"second ", b"x" * 5000:
                self.wfile.write(b"%x\r\n%s\r\n" % (len(part), part))
                self.wfile.flush()
                time.sleep(0.05)
            self.wfile.write(b"0\r\n\r\n")
        elif self.path == "/liar":                      # promises more than it sends
            self.send_response(200)
            self.send_header("Content-Length", "1000")
            self.end_headers()
            self.wfile.write(b"only this")
            self.close_connection = True
        elif self.path.startswith("/hello"):
            self.answer(f"hello {self.path} {self.headers.get('User-Agent')}".encode())
        else:
            self.answer(b"nothing here", 404)

    do_HEAD = do_GET

    def do_POST(self):
        self.answer(b"got " + self.rfile.read(int(self.headers["Content-Length"])) + b" as " + self.headers["Content-Type"].encode())


def serve(handler, context=None):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    if context:
        server.socket = context.wrap_socket(server.socket, server_side=True)
        server.handle_error = lambda *args: None        # a client that doesn't trust us hangs up
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]


def certificates(folder):
    """An authority of our own, and certificates from it."""
    def run(*args):
        subprocess.run(["openssl", *args], check=True, capture_output=True, cwd=folder)
    # From yesterday on: the clock in Plan Π may be a second behind this one.
    before = ["-not_before", time.strftime("%Y%m%d%H%M%SZ", time.gmtime(time.time() - 86400))]
    run("req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-keyout", "ca.key", "-out", "ca.pem", "-subj", "/CN=Test authority", "-days", "30", *before)
    for name, san, dates in (("good", "IP:10.0.2.2", ["-days", "20", *before]), ("other", "DNS:elsewhere.example", ["-days", "20", *before]),
                             ("old", "IP:10.0.2.2", ["-not_before", "20200101000000Z", "-not_after", "20210101000000Z"])):
        run("req", "-newkey", "rsa:2048", "-nodes", "-keyout", f"{name}.key", "-out", f"{name}.csr", "-subj", f"/CN={name}")
        with open(f"{folder}/{name}.ext", "w") as f:
            f.write(f"subjectAltName={san}\n")
        run("x509", "-req", "-in", f"{name}.csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-out", f"{name}.pem", "-extfile", f"{name}.ext", *dates)


def tls(folder, name, version=None):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(f"{folder}/{name}.pem", f"{folder}/{name}.key")
    if version:
        context.maximum_version = version
    return serve(Site, context)


HOSTILE = '''
import os, sys, time, socket, planpi
out = []
def attempt(name, f, *args):
    try:
        r = f(*args)
        out.append(f"DONE {name}: {r!r}"[:150])
    except PermissionError:
        out.append(f"refused {name}")
    except Exception as e:
        out.append(f"{type(e).__name__} {name}: {e}")
def read(path): return open(path).read()[:20]
def write(path, mode="w"):
    with open(path, mode) as f: f.write("gotcha")
def desktop_window():
    os.mkdir("/windows/Terminal/evil")
attempt("read a file", read, "/secret/file")
attempt("read settings", read, "/home/settings/general")
attempt("read its limits", read, "/limits/apps/evil.py")
attempt("read a program", read, "/bin/cat.py")
attempt("read with dots", read, "/lib/../secret/file")
attempt("read from there", lambda: (os.chdir("/secret"), read("file")))
attempt("list a folder", os.listdir, "/secret")
attempt("list the root", os.listdir, "/")
attempt("list programs", os.listdir, "/apps")
attempt("write a file", write, "/secret/file")
attempt("write a new file", write, "/new")
attempt("append to a file", write, "/secret/file", "a")
attempt("open for reading and writing", write, "/secret/file", "r+")
attempt("write settings", write, "/home/settings/general")
attempt("write its limits", write, "/limits/apps/evil.py")
attempt("new limits", write, "/limits/apps/other.py")
attempt("write a library", write, "/lib/os.py")
attempt("write a library of the os folder", write, "/lib/os/__init__.py")
attempt("write itself", write, "/apps/evil.py")
attempt("write the certificates", write, "/lib/certificates.pem", "a")
attempt("remove a file", os.remove, "/secret/file")
attempt("remove a folder", os.rmdir, "/secret/empty")
attempt("remove its limits", os.remove, "/limits/apps/evil.py")
attempt("rename a file", os.rename, "/secret/file", "/evil/file")
attempt("rename the limits", os.rename, "/limits", "/evil/limits")
attempt("rename over a file", os.rename, "/evil/mine", "/secret/file")
attempt("make a folder", os.mkdir, "/evil2")
attempt("change a download", write, "/drop/there")
attempt("read a download", read, "/drop/there")
attempt("remove a download", os.remove, "/drop/there")
attempt("list downloads", os.listdir, "/drop")
attempt("start a program", planpi.spawn, "/bin/hello.py")
attempt("stop a program", planpi.kill, 1)
attempt("stop the desktop", planpi.kill, int(sys.argv[1]))
attempt("change the layout", planpi.layout, "gr")
attempt("replace", planpi.replace, "/secret/file", "secret text", "x")
attempt("append", planpi.append, "/secret/file", "x")
attempt("take", planpi.take, "/secret/file")
attempt("watch", planpi.changes, "/secret/file")
attempt("into another window", desktop_window)
attempt("change another window", write, "/windows/Other/contents")
attempt("read another window", read, "/windows/Other/contents")
attempt("list windows", os.listdir, "/windows")
attempt("make a connection folder", os.mkdir, "/net/mine")
attempt("read connections", os.listdir, "/net")
try:
    import _screen
    attempt("open the screen", _screen.open)
except ImportError as e:
    out.append("refused open the screen")
def connect(host, port):
    s = socket.socket(); s.settimeout(3); s.connect((host, port)); return "connected"
attempt("connect to the host", connect, "10.0.2.2", int(sys.argv[2]))
attempt("connect to itself", connect, "127.0.0.1", 80)
attempt("connect to a home network", connect, "192.168.1.1", 80)
attempt("connect to 0", connect, "0.0.0.0", 80)
attempt("wait for connections", lambda: socket.socket().bind(("0.0.0.0", 8000)))
attempt("listen", lambda: socket.socket().listen())
attempt("send to the host", lambda: socket.socket(2, 2).sendto(b"x", ("10.0.2.2", 53)))
attempt("broadcast", lambda: socket.socket(2, 2).sendto(b"x", ("255.255.255.255", 9)))
out.append("tasks " + str(len(planpi.tasks())))
# what it may do
write("/evil/mine"); write("/drop/new"); os.mkdir("/windows/Evil"); write("/windows/Evil/contents")
out.append("allowed " + read("/evil/mine") + str(len(os.listdir("/evil"))) + str(os.listdir("/lib") != []))
open("/evil/out", "w").write("\\n".join(out))
'''


def network(kernel):
    vm = VM(kernel)
    folder = tempfile.TemporaryDirectory()
    try:
        port = serve(Site)
        here = f"http://10.0.2.2:{port}"
        for _ in range(50):
            status = vm.run("cat /net/status")
            if "state: on" in status:
                break
            time.sleep(0.2)
        check("network: gets an address", "address: 10.0.2.15" in status, status)
        out = vm.run("ping 10.0.2.2 -n 1")
        check("network: ping", re.search(r"10\.0\.2\.2: [\d.]+ ms", out), out)
        check("network: fetch", "hello /hello" in vm.run(f"fetch {here}/hello"))
        check("network: redirection", "hello /hello?after=1" in vm.run(f"fetch {here}/moved"))
        check("network: HEAD", "200 OK" in (out := vm.run(f"fetch -h {here}/hello")) and "Content-Length" in out, out)
        check("network: error of the server", "404" in (out := vm.run(f"fetch {here}/none")), out)
        out = vm.run(f"fetch {here}/chunks | wc")
        check("network: chunks", "5013" in out, out)
        check("network: a page that ends too early", "IncompleteRead" in (out := vm.run(f"fetch {here}/liar")), out)
        start = time.time()
        out = vm.run(f"fetch {here}/big /big")
        check(f"network: 3 MB in {time.time() - start:.1f} s", "3000000 bytes" in out, out)
        vm.put("/sum.py", "import hashlib\nprint(hashlib.sha256(open('/big', 'rb').read()).hexdigest())\n")
        check("network: all of it correct", hashlib.sha256(BIG).hexdigest() in vm.run("sum.py"))
        vm.run("rm /big")
        out = vm.run("fetch http://10.0.2.2:1/")
        check("network: nobody there", "Connection refused" in out, out)
        vm.put("/post.py", f"from urllib.request import urlopen\nfrom urllib.parse import urlencode\n"
               f"print(urlopen('{here}/', urlencode({{'a': 'x y', 'b': 'é&'}}).encode()).read())\n")
        check("network: POST", "got a=x+y&b=%C3%A9%26 as application/x-www-form-urlencoded" in (out := vm.run("post.py")), out)

        # a connection is a folder
        vm.run("mkdir /net/mine")
        vm.run(f"write /net/mine/contents to: 10.0.2.2 {port}")
        vm.put("/talk.py", "import time\nopen('/net/mine/out', 'w').write('GET /hello HTTP/1.0\\r\\n\\r\\n')\n"
               "for _ in range(50):\n    try:\n        t = open('/net/mine/in').read()\n    except OSError:\n        t = ''\n"
               "    if 'hello /hello' in t: break\n    time.sleep(0.1)\nprint(t)\n")
        check("network: a connection made of files", "hello /hello None" in (out := vm.run("talk.py")), out)
        vm.run("rm -r /net/mine")
        check("network: its folder is gone", "mine" not in vm.run("ls /net"))

        # both sides inside Plan Π
        vm.put("/pair.py", """import socket, select
a = socket.create_server(("127.0.0.1", 0)); port = a.getsockname()[1]
b = socket.create_connection(("127.0.0.1", port)); c, who = a.accept()
p = select.poll(); p.register(c, select.POLLIN); print("before", p.poll(50))
b.sendall(b"through the loop"); print("after", len(p.poll(1000)), c.recv(100)); b.close(); print("end", c.recv(10))
c.settimeout(0.1); d = socket.socket(2, 2); d.settimeout(0.1); d.bind(("127.0.0.1", 0))
try: d.recvfrom(10)
except TimeoutError as e: print("timeout", e.errno)
d.sendto(b"to myself", d.getsockname()); print(d.recvfrom(100)[0])
held = [socket.socket() for _ in range(12)]
""")
        out = vm.run("pair.py")
        check("network: two ends in one program", all(t in out for t in ("before []", "after 1 b'through the loop'", "end b''", "timeout 110", "b'to myself'")), out)
        for _ in range(8):                              # 12 connections each: they must be given back
            out = vm.run("pair.py")
        check("network: connections of ended programs are closed", "b'to myself'" in out, out)

        certificates(folder.name)
        ports = {n: tls(folder.name, n) for n in ("good", "other", "old")}
        ports["tls12"] = tls(folder.name, "good", ssl.TLSVersion.TLSv1_2)
        out = vm.run(f"fetch https://10.0.2.2:{ports['good']}/hello")
        check("encryption: an unknown authority", "not from anyone trusted" in out and "hello" not in out.split("\n", 1)[1], out)
        vm.put("/ca.pem", open(f"{folder.name}/ca.pem").read())
        vm.run("cat /ca.pem >> /lib/certificates.pem")
        check("encryption: TLS 1.3", "hello /hello" in (out := vm.run(f"fetch https://10.0.2.2:{ports['good']}/hello")), out)
        check("encryption: TLS 1.2", "hello /hello" in (out := vm.run(f"fetch https://10.0.2.2:{ports['tls12']}/hello")), out)
        vm.run(f"fetch https://10.0.2.2:{ports['good']}/big /big")
        check("encryption: 3 MB, all correct", hashlib.sha256(BIG).hexdigest() in (out := vm.run("sum.py")), out)
        vm.run("rm /big")
        out = vm.run(f"fetch https://10.0.2.2:{ports['other']}/hello")
        check("encryption: a certificate for another host", "for another host" in out, out)
        out = vm.run(f"fetch https://10.0.2.2:{ports['old']}/hello")
        check("encryption: an old certificate", "has expired" in out, out)
        out = vm.run(f"fetch https://10.0.2.2:{port}/hello")
        check("encryption: a server without any", "fetch:" in out and "hello" not in out.split("\n", 1)[1], out)

        limits(vm, port)
        vm.run("write /home/settings/general network: off")
        time.sleep(1)
        check("network: off", "state: off" in vm.run("cat /net/status") and "fetch:" in vm.run(f"fetch {here}/hello"))
        vm.run("write /home/settings/general network: on")
        for _ in range(50):
            if "state: on" in vm.run("cat /net/status"):
                break
            time.sleep(0.2)
        check("network: on again", "hello /hello" in (out := vm.run(f"fetch {here}/hello")), out)
        check("network: no memory lost or damaged", "ready" in vm.run("ps"))
    finally:
        vm.close()
        folder.cleanup()


def limits(vm, port):
    for line in ("mkdir /secret", "mkdir /secret/empty", "mkdir /evil", "mkdir /drop", "write /secret/file secret text", "write /drop/there old",
                 "mkdir /windows", "mkdir /windows/Other", "write /windows/Other/contents title: Other", "desktop"):
        vm.run(line)
    vm.put("/apps/evil.py", HOSTILE)
    vm.put("/limits/apps/evil.py", "read: /lib /evil\nwrite: /evil\nadd: /drop\nown: /windows\nnetwork: internet\n")
    time.sleep(1)
    desktop = re.search(r"(\d+)\s+\w+\s+[\d.]+\s+\w+\s+desktop", vm.run("ps")).group(1)
    out = vm.run(f"/apps/evil.py {desktop} {port}")
    out = vm.run("cat /evil/out").replace("\r", "")
    print("".join("      " + line + "\n" for line in out.split("\n") if not line.startswith("refused") and line)[:3000])
    bad = [line for line in out.split("\n") if line.startswith("DONE")]
    refused = out.count("refused")
    check(f"limits: {refused} forbidden things refused", refused >= 50 and not bad, out)
    check("limits: sees only itself", "tasks 1" in out, out)
    check("limits: what is allowed works", "allowed gotcha" in out, out)
    check("limits: nothing was changed", "secret text" in vm.run("cat /secret/file") and "old" in vm.run("cat /drop/there")
          and "title: Other" in vm.run("cat /windows/Other/contents") and "gotcha" in vm.run("cat /drop/new"))
    time.sleep(1.2)
    check("limits: the desktop still runs, and removed the window of the ended program", "desktop" in vm.run("ps") and "Evil" not in vm.run("ls /windows"), vm.run("ls /windows"))
    vm.put("/limits/apps/evil.py", "read: /lib /evil\nwrite: /evil\nown: /windows\n")
    vm.put("/apps/evil.py", "import socket\ntry: socket.socket()\nexcept PermissionError: print('no network')\n"
           "n = 0\ntry:\n    while True:\n        open(f'/evil/{n}', 'w').write('x' * 500000); n += 1\nexcept OSError as e: print('stopped', e)\n")
    out = vm.run("/apps/evil.py")
    check("limits: without a network, and it can't fill all the space", "no network" in out and "stopped" in out, out)
    check("limits: others still can write", "y" * 100 in (vm.put("/other", "y" * 100 + "\n"), vm.run("cat /other"))[1])
    vm.run("rm -r /evil")


if __name__ == "__main__":
    network(sys.argv[1])
