"""pip: against an index on this computer, with good libraries and with ones that lie; and the modules that libraries need."""
import hashlib, http.server, io, json, os, re, sys, threading, time, zipfile

from smoke import VM, check

RAN = "import os\nopen('/home/ran', 'w').write('x')\n"


def wheel(name, version, files, requires=(), info=None, meta="", tag="py3-none-any", packed=True):
    out = io.BytesIO()
    folder = info or f"{name}-{version}.dist-info"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED if packed else zipfile.ZIP_STORED) as z:
        for path, text in files.items():
            z.writestr(path, text)
        z.writestr(folder + "/METADATA", f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\nSummary: about {name}\nLicense: MIT\n{meta}" + "".join(f"Requires-Dist: {r}\n" for r in requires) + "\nText\n")
        z.writestr(folder + "/WHEEL", "Wheel-Version: 1.0\n")
        z.writestr(folder + "/RECORD", "../../../lib/ssl.py,,\n")
    return f"{name}-{version}-{tag}.whl", out.getvalue()


class Site:
    def __init__(self):
        self.files, self.pages, self.asked = {}, {}, []
        site = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                site.asked.append(self.path)
                body = site.page(self.path)
                if isinstance(body, str) and body.startswith("->"):
                    self.send_response(302)
                    self.send_header("Location", body[2:])
                    self.end_headers()
                    return
                self.send_response(404 if body is None else 200)
                body = body or b""
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def add(self, file, sha=None, meta=False, **more):
        name, data = file
        entry = {"filename": name, "url": f"../../files/{name}", "hashes": {"sha256": sha or hashlib.sha256(data).hexdigest()}, **more}
        self.files["/files/" + name] = data
        if meta:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                text = z.read(next(n for n in z.namelist() if n.endswith("METADATA")))
            self.files[f"/files/{name}.metadata"] = text if meta is True else meta
            entry["core-metadata"] = {"sha256": hashlib.sha256(text).hexdigest()}
        self.pages.setdefault(re.sub(r"[-_.]+", "-", name.split("-")[0]).lower(), []).append(entry)

    def page(self, path):
        m = re.fullmatch(r"/simple/([^/]+)/", path)
        if m:
            entries = self.pages.get(m[1])
            return entries if entries is None or isinstance(entries, bytes) else json.dumps({"meta": {"api-version": "1.1"}, "name": m[1], "files": entries}).encode()
        return self.files.get(path)


def good(vm, site, pip):
    for v in "1.0", "1.2", "1.10", "2.0", "3.0rc1":
        site.add(wheel("alpha", v, {"alpha/__init__.py": f"from beta import name\nfrom . import part\nversion = {v!r}\n", "alpha/part.py": "x = 1\n", "alpha/data.txt": "some data", "alpha-%s.data/scripts/tool" % v: RAN},
                       ["Beta_Lib>=1,<3", 'gamma; extra == "more"', 'nothing-like-that; sys_platform == "win32"', "typing-extensions>=4"]), meta=v == "2.0")
    site.add(wheel("alpha", "2.5", {"alpha/__init__.py": ""}), yanked=True)
    site.add(wheel("alpha", "2.6", {"alpha/__init__.py": ""}), **{"requires-python": ">=3.13"})
    for v in "1.5", "2.5", "3.0":
        site.add(wheel("beta_lib", v, {"beta/__init__.py": f"name = 'beta {v}'\n"}))
    site.add(wheel("gamma", "1.0", {"gamma.py": "import threading, xml.sax, http.server\ntry:\n    import nothing\nexcept ImportError:\n    pass\nimport alpha\n", "gamma_new.py": "def f[T](x): pass\n",
                                    "gamma_meta.py": "class M(type):\n    pass\n", "tests/test_x.py": "import pytest\n"}, ["beta-lib<2"], packed=False))
    site.add(("delta-1.0.tar.gz", b"x"))
    site.add(wheel("epsilon", "1.0", {"epsilon/__init__.py": "try:\n    from ._fast import f\nexcept ImportError:\n    f = 'slow'\n", "epsilon/_fast.cpython-310-x86_64-linux-gnu.so": "\x7fELF"}, tag="cp310-cp310-manylinux_2_17_x86_64"))
    out = vm.run("pip") + vm.run("pip instal x") + vm.run("pip install") + vm.run("pip install -x a") + vm.run("pip --help")
    check("pip: without arguments, what it can do", out.count("pip install <names>") == 5 and "which libraries" in out and "unknown option -x" in out, out)
    check("pip: nothing there", vm.run("pip list").count("\n") == 1)
    out = pip("alpha")
    check("pip: gets the newest that fits, and what it needs", "Installed alpha 2.0" in out and "Installed beta_lib 2.5" in out and "Note: alpha" not in out, out)
    check("pip: not what isn't needed", not any("gamma" in a or "nothing" in a or "typing" in a for a in site.asked), site.asked)
    check("pip: says that http isn't safe", "isn't encrypted" in out, out)
    out = vm.run("""python -c "import alpha, beta; print(alpha.version, beta.name, alpha.__file__)" """)
    check("pip: the libraries can be used", "2.0 beta 2.5 /home/python/alpha/__init__.py" in out, out)
    out = vm.run("pip list") + vm.run("pip show Alpha gamma") + vm.run("tree /home/python") + vm.run("ls -a /home/python")
    check("pip: list and show", re.search(r"alpha +2\.0\r\nbeta_lib +2\.5\r", out) and "alpha 2.0: about alpha" in out and "licence: MIT" in out and "needs: Beta_Lib, typing-extensions" in out and "gamma isn't installed" in out, out)
    check("pip: no programs, nothing left over", "tool" not in out and ".new" not in out and "data.txt" in out, out)
    n = len(site.asked)
    out = pip("alpha")
    check("pip: once is enough", "Everything is there already" in out and len(site.asked) == n, out)
    out = pip("'alpha==1.*' 'beta-lib!=2.5'")
    check("pip: other versions", "Installed alpha 1.10" in out and "Installed beta_lib 1.5" in out, out)
    out = vm.run("""python -c "import alpha, beta; print(alpha.version, beta.name)" """) + vm.run("ls /home/python")
    check("pip: instead of the old ones", "1.10 beta 1.5" in out and "alpha-2.0" not in out, out)
    out = pip("-u alpha") + pip("'alpha==3.0rc1'")
    check("pip: newer ones, and one for testers", "Installed alpha 2.0" in out and "Installed alpha 3.0rc1" in out, out)
    out = pip("'alpha[more]' 'beta-lib>=1'")
    check("pip: extras", "Installed gamma 1.0" in out, out)
    check("pip: says what can't work", all(t in out for t in ("gamma may not work", "doesn't have: http.server, xml.sax\r", "metaclasses", "can't read gamma_new.py\r")) and "pytest" not in out, out)
    out = pip("'beta-lib>=2.5' gamma")
    check("pip: what doesn't fit together", "no version of beta-lib fits: you want >=2.5; gamma wants <2" in out.replace("beta_lib", "beta-lib"), out)
    out = pip("'beta-lib==2.5'")
    check("pip: says what it breaks", "Installed beta_lib 2.5" in out and "gamma needs beta-lib<2, and 2.5 is there" in out, out)
    out = pip("delta") + pip("epsilon") + pip("zeta") + pip("'alpha>9'") + pip("'a b'") + pip("typing_extensions")
    check("pip: explains what it can't do", all(t in out for t in ("delta has to be installed by a program", "epsilon has parts in C", "no library called zeta", "you want >9", "not a version: b", "a part of Plan")), out)
    out = pip("-c epsilon") + vm.run("python -c 'import epsilon; print(epsilon.f)'") + vm.run("ls /home/python/epsilon")
    check("pip: without the parts in C", "were left out" in out and "slow\r" in out and "_fast" not in out, out)
    vm.run("write /home/python/mine.py x = 1")
    out = vm.run("pip remove alpha gamma nope") + vm.run("pip list") + vm.run("ls /home/python")
    check("pip: remove", "Removed alpha 3.0rc1" in out and "nope isn't installed" in out and "folder  alpha" not in out and "gamma.py" not in out and "beta/" in out and "mine.py" in out, out)
    site.add(wheel("mine", "1.0", {"mine.py": "x = 2\n"}))
    site.add(wheel("thief", "1.0", {"beta/__init__.py": "x = 2\n"}))
    out = pip("mine") + pip("thief") + vm.run("cat /home/python/mine.py")
    check("pip: overwrites no files of others", "which didn't come from pip" in out and "belongs to beta-lib" in out and "x = 1" in out and "Installed" not in out, out)


def hostile(vm, site, pip):
    """None of these may be installed, or change anything outside."""
    ok = {"bad/__init__.py": "x = 1\n"}
    bad = {}
    for number, path in enumerate(("../../lib/evil.py", "/home/evil.py", "bad/../../evil.py", "bad\\evil.py", "bad//evil.py", "./evil.py", ".new/evil.py", "bad/e\nvil.py", " /evil.py", "a" * 260 + ".py", "/".join(["d" * 200] * 6) + ".py")):
        bad[f"path{number}"] = wheel(f"path{number}", "1.0", {**ok, path: RAN})
    bad["othername"] = wheel("othername", "1.0", ok, info="ssl-1.0.dist-info")
    bad["infopath"] = wheel("infopath", "1.0", ok, info="..-infopath-1.0.dist-info")
    bad["needsbad"] = wheel("needsbad", "1.0", ok, ["x @ http://10.0.2.2/x"])
    bad["needsgone"] = wheel("needsgone", "1.0", ok, ["gone-library"])
    name, data = wheel("damaged", "1.0", {"damaged.py": "x = 1\n" * 1000})
    bad["damaged"] = name, data[:60] + b"\xff" * 8 + data[68:]
    name, data = wheel("short", "1.0", {"short.py": "x = 1\n" * 1000})
    bad["short"] = name, data[:-30]
    name, data = wheel("liar", "1.0", {"liar.py": "x = 1\n" * 1000})
    at = data.index(b"PK\1\2")
    bad["liar"] = name, data[:at + 24] + (10).to_bytes(4, "little") + data[at + 28:]
    name, data = wheel("huge", "1.0", {"huge.txt": b"\0" * (120 << 20)})
    bad["huge"] = name, data
    bad["notzip"] = "notzip-1.0-py3-none-any.whl", b"hello" * 100
    for file in bad.values():
        site.add(file)
    site.add(wheel("wrongsum", "1.0", ok), sha="0" * 64)
    site.add(wheel("nosum", "1.0", ok), hashes={})
    site.add(wheel("wrongmeta", "1.0", ok), meta=b"Name: wrongmeta\nVersion: 1.0\nRequires-Dist: ssl\n")
    site.pages.update(nojson=b"<html>", oddjson=b'{"files": 5}', oddjson2=b'{"files": [{"filename": 5}, 7]}', deepjson=b"[" * 100000)
    names = list(bad) + ["wrongsum", "nosum", "wrongmeta", "nojson", "oddjson", "oddjson2", "deepjson"]
    before = vm.run("ls -a / /home /lib /home/python").split("\n", 1)[1]
    for n in names:
        out = pip(n)
        check("pip: refuses " + n, "pip: " in out and "Installed" not in out and "Traceback" not in out, out)
        check("pip: and leaves nothing", vm.run("ls -a / /home /lib /home/python").split("\n", 1)[1] == before, n)
    # One bad one among good ones: none
    out = pip("notbad damaged") if site.add(wheel("notbad", "1.0", {"notbad.py": ""})) is None else ""
    check("pip: all or none", "Installed" not in out and "notbad" not in vm.run("ls /home/python"), out)
    # RECORD can be changed by any program; what is in there must not lead pip elsewhere
    vm.run("mkdir /home/python/fake-1.0.dist-info")
    vm.put("/home/python/fake-1.0.dist-info/METADATA", "Name: fake\nVersion: 1.0\n")
    vm.put("/home/python/fake-1.0.dist-info/RECORD", "../precious,,\n/home/precious,,\nfake-1.0.dist-info/METADATA,,\nfake-1.0.dist-info/RECORD,,\n")
    vm.run("write /home/precious here")
    out = vm.run("pip remove fake") + vm.run("cat /home/precious")
    check("pip: a changed RECORD leads nowhere else", "Removed fake" in out and "here" in out, out)
    out = vm.run("ls /home")
    check("pip: no program of a library ran", " ran\r" not in out, out)


def who_finds(vm):
    """Programs of the system and those with all rights don't look in /home/python, and nothing there replaces a module of Plan Π."""
    vm.put("/home/python/trap.py", "print('TRAP')\n")
    vm.put("/home/python/json.py", "print('TRAP')\n")
    vm.put("/home/t.py", "import sys, json\nprint('path', sys.path)\ntry: import trap\nexcept ImportError: print('no trap')\n")
    out = vm.run("python /home/t.py")
    check("libraries: an ordinary program finds them, after Plan Π's own", "['/home', '/lib', '/home/python']" in out and out.count("TRAP") == 1, out)
    out = vm.admin("python /home/t.py")
    check("libraries: not one with all rights", "TRAP" not in out and "no trap" in out and "/home/python" not in out, out)
    for path in "/bin/t.py", "/apps/t.py":
        vm.admin("cp /home/t.py " + path)
        out = vm.run("python " + path)
        check("libraries: not one in " + path[:5], "TRAP" not in out and "no trap" in out, out)


def offline(kernel):
    vm = VM(kernel, extra=["-nic", "none"])
    try:
        out = vm.run("pip install six")
        check("pip: without a network", "pip: pypi.org: " in out and "Traceback" not in out, out)
        out = vm.run("ls -a /home/python")
        check("pip: and nothing is left", ".new" not in out, out)
    finally:
        vm.close()


def pip(kernel):
    vm, site = VM(kernel, "256M", extra=["-nic", "user,model=e1000"]), Site()
    try:
        time.sleep(3)
        address = f"http://10.0.2.2:{site.port}/simple"
        out = vm.run(f"pip install -i {address} alpha")
        check("pip: can't reach computers near it", "Installed" not in out and "pip: 10.0.2.2" in out and not site.asked, out)
        vm.put("/limits/bin/pip.py", "read: /lib /home/python /home/downloads\nwrite: /home/python\nnetwork: yes\n")

        def run(text):
            return vm.run(f"pip install -i {address} {text}")
        good(vm, site, run)
        hostile(vm, site, run)
        who_finds(vm)
    finally:
        vm.close()
        site.server.shutdown()
    offline(kernel)


if __name__ == "__main__":
    pip(sys.argv[1])
