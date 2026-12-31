"""far [-w] [-p PORT] [-i KEY] user@server:folder [name]
A folder of another computer, as /far/<name>: programs can read what is in it. It takes an SSH server there, as for ssh.

    far ann@192.168.1.5:projects        your folder "projects" there is /far/projects
    far ann@server:/srv/music music     /srv/music there is /far/music
    far -w ann@server:notes             and programs can save, rename and delete there
    far                                 which there are
    far -d music                        that is enough: the folder goes, and the connection

  -w        what is in the folder can be changed; for good, as nothing is kept there of what it was
  -p PORT   another port than 22
  -i KEY    only this key of those in /home/ssh/keys, instead of all

Without -w, nothing can be changed there. All programs can read it, except those with limits: see "hide:" in /limits/everyone, and spaces."""
import os
import re
import select
import sys
import time
from textwrap import wrap

import planpi
import sshlib
from sftplib import AT_END, EMPTIED, SFTP, Refused, FOLDER, pack_list
from sshlib import SSHError
from sshlogin import Plain, connect

NOTES = "/home/ssh/far"                         # for each folder a file: where it is from. When that is removed, it is over
PATIENCE = 15                                   # seconds for an answer of the server
CHANGES = " (can be changed)"                   # at the end of such a note
AGAIN = 5                                       # seconds between attempts to connect again
STAT, LIST, READ, WRITE, CREATE, RESIZE, MKDIR, REMOVE, RENAME, ABOUT = range(10)
AT = {0xffffffff: AT_END, 0xfffffffe: EMPTIED}  # offsets that are none
LOST = 5


caller = "far"                                  # or scp, sftp: with --for


def fail(text, status=1):
    print(caller + ": " + text, file=sys.stderr)
    if in_windows():
        show(text)
    sys.exit(status)


def in_windows():
    """Whether it was started from the desktop, so that nobody sees what it prints."""
    try:
        planpi.key_ready()
        return False
    except OSError:
        return planpi.graphics()


def show(text, **more):
    from window import dialog
    lines = sum([wrap(line, 68) or [""] for line in text.strip().split("\n")], [])
    return dialog("Files of another computer", "\n".join(lines[-20:]), **more)


def arguments(args):
    port = key = off = None
    changes, only = False, 0
    while args and args[0].startswith("-"):
        a = args.pop(0)
        if a == "--help":
            print(__doc__)
            sys.exit()
        if a == "-w":
            changes = True
            continue
        if a not in ("-p", "-i", "-d", "--for") or not args:
            fail("use: " + __doc__.split("\n")[0], 2)
        value = args.pop(0)
        if a == "--for":                        # scp:12: only for the program with this number, which removes the note when it is done
            global caller
            caller, _, only = value.partition(":")
            only = int(only)
        elif a == "-d":
            off = value
        elif a == "-i":
            key = value
        elif value.isdigit() and 0 < int(value) < 65536:
            port = int(value)
        else:
            fail("the port is a number from 1 to 65535", 2)
    if len(args) > 2 or off and args or changes and not args:
        fail("use: " + __doc__.split("\n")[0], 2)
    return args, port or 22, key, off, changes, only


def good_name(name):
    return 0 < len(name.encode()) < 256 and name[0] not in ".-" and "/" not in name and min(name) >= " " and name != "log"


def show_all():
    try:
        names = sorted(os.listdir(NOTES))
    except OSError:
        names = []
    any_there = False
    for n in names:
        if os.path.isdir("/far/" + n):
            with open(f"{NOTES}/{n}") as f:
                text = f.read().strip()
            if "\n" not in text:                # else it is one of scp or sftp
                any_there = True
                print(f"/far/{n:<16} {text}")
    if not any_there:
        print("No folder of another computer is here. For one: far user@server:folder")


class Server:
    """The connection, which is made again when it was lost."""

    def __init__(self, ui, user, host, port, key, folder, changes):
        self.changes = changes
        self.ui, self.user, self.host, self.port, self.key, self.folder = ui, user, host, port, key, folder
        self.answers = {}                       # what the user typed, for the next time; never on the disk
        self.asking = True
        self.files = None
        self.tried = time.ticks_ms()
        self.limit = None

    # for sshlogin
    def tell(self, text):
        if self.asking:
            self.ui.tell(text)

    def ask(self, prompt, shown=True):
        if not self.asking:
            return self.answers.pop(prompt, None)       # only once: if it isn't right any more, that's it
        answer = self.ui.ask(prompt, shown)
        if answer is not None and not shown:
            self.typed[prompt] = answer
        return answer

    def wait(self, sock, writing=False):
        poll = select.poll()
        poll.register(sock, select.POLLOUT if writing else select.POLLIN)
        if not poll.poll(PATIENCE * 1000):
            raise SSHError("The server doesn't answer")

    def connect(self):
        self.tried = time.ticks_ms()
        self.typed = {} if self.asking else dict(self.answers)
        t = connect(self, self.user, self.host, self.port, self.key, 30 if self.asking else 10)
        try:
            self.files = SFTP(t, self.folder, self.changes)
        except BaseException:
            t.close()
            raise
        self.answers = self.typed

    def lost(self):
        if self.files:
            self.files.t.close()
            self.files = None

    def ready(self):
        """Whether there is a connection; tries to get one, but not all the time."""
        if not self.files and time.ticks_diff(time.ticks_ms(), self.tried) > AGAIN * 1000:
            try:
                self.connect()
            except (SSHError, OSError):
                self.tried = time.ticks_ms()
        return self.files is not None


def answer(served, server, question):
    n, kind, path, offset, size, to = question
    if not server.ready():
        served.fail(n, LOST)
        return
    server.files.begin()
    try:
        if kind == STAT:
            found = server.files.find(path)
            if not found:
                served.reply(n, -1, 0, None)
            else:
                served.reply(n, -2 if found[1] == FOLDER else min(found[2], 0x7fffffff), found[3] & 0xffffffff, None)
        elif kind == LIST:
            files = server.files.listing(path)
            served.fail(n, 2) if files is None else served.reply(n, 0, 0, pack_list(files))
        elif kind == ABOUT:
            served.reply(n, server.files.about(path), 0, None)
        elif kind == READ:
            data = server.files.read(path, offset, size)
            served.fail(n, 2) if data is None else served.reply(n, 0, 0, data)
        else:
            if kind == WRITE:
                server.files.write(path, offset, to, AT.get(offset, 0))
            elif kind == CREATE:
                server.files.create(path)
            elif kind == RESIZE:
                server.files.resize(path, offset)
            elif kind == MKDIR:
                server.files.mkdir(path)
            elif kind == REMOVE:
                server.files.remove(path)
            elif kind == RENAME:
                server.files.rename(path, to)
            else:
                raise Refused(95)
            served.reply(n, 0, 0, None)
    except Refused as e:
        served.fail(n, e.number)
    except (SSHError, OSError, ValueError):     # ValueError: what came can't be understood
        server.lost()
        served.fail(n, LOST)
    except MemoryError:
        server.files.files.clear()
        served.fail(n, 12)


def serve(served, server, note, only):
    watch = planpi.Watch(NOTES)
    watch.look()
    poll = select.poll()
    poll.register(served, select.POLLIN)
    poll.register(watch, select.POLLIN)
    heard = time.ticks_ms()
    while True:
        poll.poll(1000 if only else 20000)
        try:
            question = served.next()
        except MemoryError:                     # whoever asked gets an error, later
            if server.files:
                server.files.files.clear()
            continue
        if question:
            answer(served, server, question)
            heard = time.ticks_ms()
            continue
        watch.look()
        if not os.path.exists(note) or not served.wanted():
            return
        if server.files and time.ticks_diff(time.ticks_ms(), heard) > 60000:
            try:                                # so that routers on the way don't forget the connection
                server.files.alive()
            except (Refused, SSHError, OSError, ValueError):
                server.lost()
            heard = time.ticks_ms()


def main():
    args, port, key, off, changes, only = arguments(sys.argv[1:])
    if off is not None:
        off = off.rstrip("/").rpartition("/")[2]
        if not good_name(off) or not os.path.isfile(f"{NOTES}/{off}"):
            fail(f"there is no /far/{off} of far")
        os.remove(f"{NOTES}/{off}")
        return
    if not args:
        show_all()
        return
    m = re.match(r"([^@\s:]+)@([^@:\s/]+)(?::(.*))?$", args[0])
    if not m or m[2].startswith("-"):
        fail("which folder? Like this: far ann@server:folder", 2)
    user, host, folder = m[1], m[2], (m[3] or "").strip()
    if folder == "~" or folder.startswith("~/"):
        folder = folder[2:]
    name = args[1] if len(args) > 1 else folder.rstrip("/").rpartition("/")[2] or host
    if not good_name(name):
        fail(f"give it another name, after the folder: {args[0]} name", 2)
    if os.path.exists("/far/" + name):
        fail(f"there is a /far/{name} already; give it another name, after the folder, or: far -d {name}", 2)
    server = Server(Plain(), user, host, port, key, folder, changes)
    try:
        server.connect()
        home = server.files.home() if only else ""
        if "\n" in home:
            raise SSHError("Your home there has a name that Plan Π can't have")
    except Refused:
        fail("the server doesn't say where your home is")
    except SSHError as e:
        fail(str(e))
    served = planpi.serve(name, changes, only)
    if not served:
        server.lost()
        fail(f"/far/{name} can't be made; there can be 8 of them")
    note = f"{NOTES}/{name}"
    os.makedirs(NOTES, exist_ok=True)
    with open(note, "w") as f:
        f.write(f"{user}@{host}:{server.files.top}" + (f" (port {port})" if port != 22 else "") + (CHANGES if changes else "") + "\n" + (home + "\n" if only else ""))
    if not only:
        print(f"/far/{name} is {server.files.top} on {host}, {'and can be changed' if changes else 'only to read'}. The end: far -d {name}")
    server.asking = False
    planpi.release()
    try:
        serve(served, server, note, only)
    finally:
        server.lost()
        if os.path.exists(note):
            os.remove(note)


main()
