"""The FTP server, with Python's client on this computer: who may connect, passwords, folders and files."""
import ftplib, io, random, re, socket, sys, tempfile, time

from smoke import VM, check


def free_ports(count):
    while True:
        first = random.randrange(20000, 50000)
        try:
            for p in range(first, first + count):
                with socket.socket() as s:
                    s.bind(("", p))
            return first
        except OSError:
            pass


def other_address():
    """An address of this computer that isn't 127.0.0.1: Plan Π sees it as another computer."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))             # sends nothing
            return s.getsockname()[0]
        except OSError:
            return None


def ftp(kernel):
    first = free_ports(6)
    forward = "".join(f",hostfwd=tcp::{p}-:{21 if p == first else p}" for p in range(first, first + 6))
    vm = VM(kernel, "128M", extra=("-nic", "user,model=e1000" + forward))
    try:
        use(vm, first)
    finally:
        vm.close()


def use(vm, first):
    def refused(host="127.0.0.1"):
        """Cut off without a word."""
        try:
            with socket.create_connection((host, first), 10) as s:
                return s.recv(100) == b""
        except ConnectionResetError:
            return True

    def client(name="ann", password="secret one", host="127.0.0.1"):
        c = ftplib.FTP(timeout=20)
        c.encoding = "utf-8"
        c.connect(host, first)
        c.login(name, password)
        return c

    def fails(f, *args):
        try:
            f(*args)
            return False
        except ftplib.all_errors as e:
            return str(e)[:3] or True

    def get(c, name, rest=None):
        out = []
        c.retrbinary("RETR " + name, out.append, rest=rest)
        return b"".join(out)

    def user(*args, password):
        vm.send("sudo ftp user " + " ".join(args))
        vm.give_password()
        vm.wait("Password: ")
        vm.type(password + "\r")
        return vm.prompt()

    check("ftp: off at first", refused() and "ftpd" not in vm.run("ps"))
    out = vm.run("ftp")
    check("ftp: says so", "is off" in out and "nobody" in out and "no users" in out, out)
    vm.run(f"write /passive.py import ftp_settings; ftp_settings.change('passive', '{first + 1}-{first + 5}')")
    vm.run("/passive.py")
    out = user("ann", password="short")
    check("ftp: a password that is too short", "at least 6" in out, out)
    user("ann", password="secret one")
    user("bob", "/public", "read", password="secret two")
    out = vm.run("cat /ftp/users/ann")
    check("ftp: passwords can't be read from the files", "secret" not in out and "folder: /ftp/files" in out, out)
    vm.run("write /public/news what is new")
    vm.run("write /hidden/file top secret")
    vm.run("ftp on")
    time.sleep(1.5)
    out = vm.run("ps")
    check("ftp: runs in user mode", re.search(r"user +ftpd.py", out), out)
    check("ftp: nobody may connect until somebody is allowed", refused())
    out = vm.run("ftp allow 10.0.2.300")
    check("ftp: an address that is none", "not an address" in out, out)
    vm.run("ftp allow 10.0.2.2")
    time.sleep(2)
    other = other_address()
    if other:
        check("ftp: other addresses are cut off", refused(other), other)
        time.sleep(1)                               # it hangs up first, then it writes
        out = vm.run("cat /ftp/state/log")
        check("ftp: and written down", f"{other} refused: not in the list" in out, out)
    check("ftp: a wrong password", fails(client, "ann", "secret two") == "530" and fails(client, "nobody", "secret one") == "530")
    check("ftp: nothing without a password", (lambda c: (c.connect("127.0.0.1", first), fails(c.nlst), fails(c.sendcmd, "STAT"), c.close())[1:3] == ("530", "530"))(ftplib.FTP(timeout=20)))

    c = client()
    c.trust_server_pasv_ipv4_address = True         # as FileZilla does: it goes where the server says
    check("ftp: says where this computer finds the files", c.nlst() == [] and c.makepasv()[0] == "127.0.0.1")
    vm.run("ftp address 192.168.77.5")
    data = bytes(random.Random(1).randrange(256) for _ in range(1500000))
    begun = time.time()
    c.storbinary("STOR big file.bin", io.BytesIO(data))
    middle = time.time()
    back = get(c, "big file.bin")
    check("ftp: sends and gets a file", back == data, (len(back), len(data)))
    print(f"      1.5 MB in {middle - begun:.1f} s, and back in {time.time() - middle:.1f} s")
    check("ftp: goes on in the middle", get(c, "big file.bin", 1000000) == data[1000000:])
    c.storbinary("STOR big file.bin", io.BytesIO(b"new end"), rest=1499990)
    check("ftp: and sends the rest", get(c, "big file.bin") == data[:1499990] + b"new end" + data[1499997:])
    c.storbinary("APPE Καλημέρα.txt", io.BytesIO("ένα ".encode()))
    c.storbinary("APPE Καλημέρα.txt", io.BytesIO("δύο".encode()))
    check("ftp: Greek names, and adding", get(c, "Καλημέρα.txt").decode() == "ένα δύο" and "Καλημέρα.txt" in c.nlst(), c.nlst())
    c.mkd("folder")
    c.cwd("folder")
    c.storbinary("STOR one", io.BytesIO(b""))
    c.rename("one", "two")
    check("ftp: folders", c.pwd() == "/folder" and c.nlst() == ["two"] and c.size("two") == 0, (c.pwd(), c.nlst()))
    c.cwd("..")
    lines = []
    c.retrlines("LIST -la", lines.append)
    check("ftp: a long list", len(lines) == 3 and any(re.match(r"d\S+ .* folder$", l) for l in lines) and any(re.match(r"-\S+ .* 1500000 \w{3} +\d+ \d\d:\d\d big file.bin$", l) for l in lines), lines)
    facts = dict(c.mlsd())
    check("ftp: a list for programs", facts["big file.bin"]["size"] == "1500000" and facts["folder"]["type"] == "dir" and abs(int(facts["folder"]["modify"][:4]) - time.gmtime().tm_year) < 2, facts)
    check("ftp: a folder that isn't empty stays", fails(c.rmd, "folder") == "550")
    c.delete("folder/two")
    c.rmd("folder")
    check("ftp: deletes", sorted(c.nlst()) == ["big file.bin", "Καλημέρα.txt"], c.nlst())

    outside = [fails(get, c, p) for p in ("../users/ann", "/../../settings", "/hidden/file", "../../hidden/file", "/ftp/users/ann", "....//users/ann", "..\\users\\ann")]
    check("ftp: nothing outside the folder", all(r == "550" for r in outside), outside)
    c.cwd("/../../..")
    check("ftp: the top is the folder of the user", c.pwd() == "/" and "big file.bin" in c.nlst(), c.pwd())
    check("ftp: nor can it be written", [fails(c.storbinary, "STOR " + p, io.BytesIO(b"x")) for p in ("../settings",)] == [False] and "x" == get(c, "settings").decode())
    c.delete("settings")
    check("ftp: it connects to nobody", fails(c.sendcmd, "PORT 10,0,2,2,0,80") == "502")
    for line in "RETR", "CWD " + "x" * 900, "RNTO x", "REST -1", "TYPE", "SIZE /", "RETR a\x01b", "EPSV 2", "MLST nothing", "STOR /":
        code = fails(c.sendcmd, line)
        check(f"ftp: nonsense: {line[:12]!r}", code in ("425", "501", "502", "503", "504", "522", "550"), code)
    raw = c.sock
    raw.sendall(b"\xff\xfe\x00\r\nNOOP \xff\r\nNOOP\r\n")
    check("ftp: bytes that aren't text", [c.getline()[:3] for _ in range(3)] == ["502", "501", "200"])

    stopped = c.transfercmd("STOR half")
    stopped.sendall(b"x" * 100000)
    time.sleep(0.5)
    c.close()                                       # without the end of the file
    stopped.close()
    time.sleep(1.5)
    c = client()
    names = c.nlst()
    check("ftp: a broken connection leaves nothing behind", not any("upload" in n for n in names + vm.run("ls -a /ftp/files").split()), names)

    b = client("bob", "secret two")
    check("ftp: a user who can only read", get(b, "news").strip() == b"what is new" and fails(b.storbinary, "STOR x", io.BytesIO(b"x")) == "550" and fails(b.delete, "news") == "550"
          and fails(b.mkd, "x") == "550" and fails(b.rename, "news", "x") == "550" and b.nlst() == ["news"], b.nlst())
    port = b.makepasv()[1]
    if other:
        with socket.create_connection((other, port), 10) as thief:      # from another address than the client's
            b.putcmd("RETR news")
            thief.settimeout(10)
            try:
                stolen = thief.recv(100)
            except ConnectionResetError:
                stolen = b""
            check("ftp: nobody else gets the file", stolen == b"", stolen)

    if other:
        vm.run(f"ftp allow {other.rpartition('.')[0]}.0/24")
        time.sleep(2.5)
        check("ftp: a new list holds at once, also for those who are there", fails(c.nlst) and refused())
        o = client(host=other)
        o.trust_server_pasv_ipv4_address = True
        check("ftp: and where others do", o.makepasv()[0] == "192.168.77.5")
        o.trust_server_pasv_ipv4_address = False
        check("ftp: a whole network", "big file.bin" in o.nlst())
        o.close()
        vm.run("ftp allow 10.0.2.2")
        time.sleep(2)
    wrong = [fails(client, "ann", f"guess {n}") for n in range(4)]
    check("ftp: too many wrong passwords", refused() or wrong and fails(client, "ann", "guess") and refused(), wrong)
    vm.run("ftp off")
    time.sleep(1)
    check("ftp: off", refused() and "ftpd" not in vm.run("ps"))
    vm.run("rm /limits/bin/ftpd.py")
    out = vm.run("/bin/ftpd.py")
    check("ftp: never without limits", "is missing" in out, out)


def after_a_restart(kernel):
    first = free_ports(1)
    with tempfile.NamedTemporaryFile() as disk:
        disk.truncate(32 << 20)
        for start in 0, 1:
            vm = VM(kernel, "128M", disk.name, extra=("-nic", f"user,model=e1000,hostfwd=tcp::{first}-:21"))
            try:
                if not start:
                    vm.run("ftp allow 10.0.2.2")
                    vm.run("ftp on")
                    vm.send("poweroff")
                    vm.p.wait(20)
                    continue
                time.sleep(3)
                with socket.create_connection(("127.0.0.1", first), 10) as s:
                    s.settimeout(10)
                    check("ftp: on again after a restart", s.recv(100)[:3] == b"220")
            finally:
                vm.close()


if __name__ == "__main__":
    ftp(sys.argv[1])
    after_a_restart(sys.argv[1])
