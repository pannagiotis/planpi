"""facesd: asks a mail server (IMAP, always encrypted) for the messages that nobody has read yet, for /apps/faces.py.

faces starts it, and gives it three lines to read: the servers to try, the user and the password. Each
message becomes a file in /home/faces/mail. Nothing changes on the server: the messages stay unread there. What
arrives from the network can do no harm here: /limits/bin/facesd.py has all that this program may do."""
import os
import re
import ssl
import sys
import time

import planpi
from imap import Refused, Server
from mailtext import headers, plain, sender, when

MAIL, STATE = "/home/faces/mail", "/home/faces/state"
EVERY = 30                                      # seconds between two looks
MOST = 60                                       # messages; of more, the newest
LATER = "I'll try again."


def say(state, text, server=""):
    planpi.replace(STATE + "/status", None, f"state: {state}\nserver: {server}\ntext: {text}\n")


def unread(server):
    """The numbers of the newest messages that nobody has read."""
    server.ask("NOOP")                          # now it may tell of new ones
    found = set()
    for got in server.ask("UID SEARCH UNSEEN"):
        if got[0][:8].upper() == b"* SEARCH":
            found.update(int(n) for n in got[0][8:].split() if n.isdigit() and len(n) < 11)
    return sorted(found)[-MOST:]


def fetch(server, uids):
    """Yields (number, header) of messages."""
    for got in server.ask(f"UID FETCH {','.join(map(str, uids))} (UID BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])"):
        uid = re.search(rb"\bUID (\d{1,10})\b", b" ".join(got[::2]))
        if b" FETCH " in got[0].upper() and uid and int(uid[1]) in uids:
            yield int(uid[1]), headers(got[1] if len(got) > 1 else b"")


class Box:
    """The files in /home/faces/mail, and which messages they are for. One without a file: the user has removed it."""

    def __init__(self, name):
        self.file, self.name, self.known = STATE + "/known", name, set()
        try:
            with open(self.file) as f:
                first, numbers = f.read().split("\n")[:2]
            old = {int(n) for n in numbers.split()}
            if first == name:
                self.known = old
            else:                               # another account, or the server has counted anew
                self.remove(old)
        except (OSError, ValueError):
            pass

    def remove(self, uids):
        for uid in uids:
            try:
                os.remove(f"{MAIL}/{uid}")
            except OSError:
                pass

    def update(self, server, first):
        now = set(unread(server))
        gone, new = self.known - now, sorted(now - self.known)
        self.remove(gone)                       # read by now, somewhere
        for uid, head in fetch(server, new) if new else ():
            name, address = sender(head.get("from", ""))
            at = when(head.get("date", "")) if first else time.strftime("%d %b %H:%M").lstrip("0")
            planpi.replace(f"{MAIL}/{uid}", None, f"from: {name}\naddress: {address}\nsubject: {plain(head.get('subject', ''))}\ntime: {at}\n")
        if gone or new:
            self.known = now
            planpi.replace(self.file, None, f"{self.name}\n{' '.join(map(str, sorted(now)))}\n")


def wanted():
    """Whether faces, which has started this, still runs."""
    with open(f"/proc/{os.getpid()}/parent") as f:
        return f.read().strip() != "0"


def work(hosts, user, password):
    problem, unsafe = None, None
    for name in hosts:
        host, _, port = name.partition(":")
        say("trying", f"Connecting to {name}...")
        try:
            server = Server(host, int(port or 993))
            break
        except ssl.SSLCertVerificationError as e:
            unsafe = f"The server can't prove that it is {host}, so it doesn't get the password ({e})"
        except ssl.SSLError as e:
            unsafe = unsafe or f"No encrypted connection with {name}, so it doesn't get the password ({e})"
        except (OSError, ValueError) as e:
            problem = problem or f"{name} doesn't answer ({e})."
    else:
        raise OSError(unsafe or problem or "which server?")
    say("trying", f"{name} is there. Logging in...", name)
    try:
        server.ask("LOGIN", user.encode(), password.encode())
    except Refused as e:
        raise Refused(f"The server doesn't take this address and password: {e}") from None
    count = b""
    for got in server.ask("EXAMINE INBOX"):     # only to look: SELECT could mark messages as read
        m = re.search(rb"UIDVALIDITY (\d+)", got[0])
        count = m[1] if m else count
    box, first = Box(f"{user} {name} {count.decode()}"), True
    while True:
        box.update(server, first)
        first = False
        say("on", "Looked at " + time.strftime("%H:%M"), name)
        for _ in range(EVERY):
            if not wanted():
                return
            time.sleep(1)


def main():
    if "--help" in sys.argv:
        sys.exit(print(__doc__))
    try:
        hosts, user, password = input().split(), input(), input()
    except EOFError:
        sys.exit(__doc__)
    while wanted():
        try:
            work(hosts, user, password)
        except Refused as e:                    # not again: some servers lock an account after a few
            return say("refused", str(e))
        except (OSError, ValueError, MemoryError) as e:
            text = str(e) or "there is no connection"
            say("waiting", f"{text[:1].upper()}{text[1:]} {LATER}")
        for _ in range(EVERY):
            if not wanted():
                return
            time.sleep(1)


if __name__ == "__main__":
    main()
