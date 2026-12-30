"""Logging in on another computer, for ssh and far: asking the user, and the keys in /home/ssh/keys."""
import os
import select
import sys
from textwrap import wrap

import notice
import planpi
import sshlib
from sshlib import KEYS, SSHError


def load_keys(only, tell):
    """[(name, KeyFile)]"""
    try:
        names = sorted(n for n in os.listdir(KEYS) if not n.endswith(".pub") and not n.startswith("."))
    except OSError:
        names = []
    if only:
        only = only.rpartition("/")[2]
        if only not in names:
            raise SSHError(f"There is no key {only} in {KEYS}")
        names = [only]
    keys = []
    for name in names:
        try:
            with open(f"{KEYS}/{name}") as f:
                keys.append((name, sshlib.KeyFile(f.read(65536))))
        except (SSHError, OSError, UnicodeError) as e:
            tell(f"The key {name} isn't used: {e}\n")
    return keys


class Plain:
    """For a command: questions are asked in the terminal, or in windows if there is no keyboard."""

    told = ""                                   # what a window with a question must show, too

    def tell(self, text):
        self.told = (self.told + text)[-4000:]
        sys.stderr.write(text)

    def ask(self, prompt, shown=True):
        try:
            planpi.key_ready()                   # also in a pipe, there may be a keyboard
        except OSError:
            pass
        else:
            return self.keyboard(prompt, shown)
        if not planpi.graphics():
            raise SSHError("There is nobody to ask: " + prompt)
        from window import dialog
        text, self.told = self.told, ""
        return dialog("ssh", "\n".join(sum([wrap(line, 68) or [""] for line in (text + prompt).strip().split("\n")], [])[-20:]), field="", secret=not shown)

    def keyboard(self, prompt, shown):
        self.tell(prompt)
        line = ""
        try:
            while True:
                k = planpi.key()
                if k in (3, 4, 27) or k in (10, 13):
                    self.tell("\n")
                    return line if k in (10, 13) else None
                if k == 8:
                    if line and shown:
                        self.tell("\b \b")
                    line = line[:-1]
                elif 32 <= k < planpi.SPECIAL:
                    line += chr(k)
                    if shown:
                        self.tell(chr(k))
        finally:
            planpi.raw(False)

    def wait(self, sock, writing=False):
        select.select([] if writing else [sock], [sock] if writing else [], [])


def connect(ui, user, host, port, key, timeout=30):
    """Returns the Transport, logged in."""
    name = sshlib.host_name(host, port)

    def check_host(blob):
        known = sshlib.known_keys(name)
        kind = sshlib.Reader(blob).text()
        if known.get(kind) == blob:
            return True
        mark = sshlib.fingerprint(blob)
        if known:
            raise SSHError(f"""The key of {name} is another one than before!

Either the server was set up anew, or somebody is between you and it and would see all you type.
Its key is now {mark}.
If you know that this is right: ssh -R {name.replace("[", "").replace("]", "")}""")
        ui.tell(f"Plan Π doesn't know {name} yet. Its key ({kind}) is\n{mark}\nOn the server, ssh-keygen -lf /etc/ssh/ssh_host_*.pub shows the right one.\n")
        while True:
            answer = ui.ask("Is this the right server? (yes/no) ")
            if answer is None or answer.strip().lower() in ("no", "n"):
                return False
            if answer.strip().lower() == "yes":
                break
            ui.tell('Please type "yes" or "no".\n')
        sshlib.remember_key(name, blob)
        return True
    ui.tell(notice.REMOTE.replace("\n", " ") + "\n")
    t = sshlib.connect(host, port, ui.wait, check_host, timeout)
    try:
        keys = load_keys(key, ui.tell)
        if keys and not sshlib.hidden():
            ui.tell(sshlib.NOT_HIDDEN)
        sshlib.log_in(t, user, keys, ui.ask, ui.tell)
    except BaseException:
        t.close()
        raise
    return t
