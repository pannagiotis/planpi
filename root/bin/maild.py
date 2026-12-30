"""maild: gets and sends mail for /apps/mail.py, which starts it: IMAP and SMTP, always encrypted.

It is given six lines to read: the servers to get mail from, those to send it with, the user, the password, the
user's name, and the time zone, such as +0200 (or nothing: then it is that of the newest message sent).

    /home/mail/boxes/INBOX/123/info     a message: from, to, subject, date, seen and so on
    /home/mail/boxes/INBOX/123/body     its text
    /home/mail/boxes/INBOX/123/page     the same as a page (HTML), if there is one and it was opened: just as it came
    /home/mail/boxes/INBOX/123/inside-1 a picture that belongs into the page, after the order "pictures"
    /home/mail/boxes/INBOX/123/files/   its attachments, after the order "files"
    /home/mail/state/folders            the folders: name here, what it is for, name there
    /home/mail/state/status, said       how the connection is; what became of the orders
    /home/mail/state/do                 orders, a line for each: look FOLDER; open, read, unread, delete NUMBER FOLDER;
                                        pictures NUMBER FOLDER: those inside of the message;
                                        files NUMBER FOLDER: all attachments, for a message that takes them along;
                                        save PART NUMBER FOLDER: an attachment, as the file state/saved/PART NUMBER FOLDER; send: what is in the outbox
    /home/mail/outbox/NAME              a message to send: lines "to:", "cc:", "subject:", an empty line, the text. It becomes
                                        NAME.going and is gone when it was sent; else it is NAME.unsent, and NAME.wrong says why
    /home/mail/outbox/NAME.files/       its attachments: all files in there, with these names
                                        With "draft: yes" it isn't sent, but put into the folder for drafts. "replaces: NUMBER FOLDER" is the
                                        draft that it was before: that is deleted when this one is sent or saved

What arrives can do no harm here: /limits/bin/maild.py has all that this program may do."""
import os
import re
import shutil
import socket
import ssl
import sys
import time
from binascii import b2a_base64

import mailtext
import planpi
from imap import Refused, Server

BOXES, STATE, OUTBOX = "/home/mail/boxes", "/home/mail/state", "/home/mail/outbox"
EVERY = 30                                      # seconds between two looks
MOST = 100                                      # messages of a folder; of more, the newest
AT_ONCE, TEXT = 65536, 1 << 18                  # texts up to this come by themselves; and no more of one than this
PIECE, LARGEST = 1 << 17, 24 << 20              # of an attachment
MOST_FILES = 18 << 20                           # bytes of all that go with one message: coded it is a third more, and most servers take 25 MB
LATER = "I'll try again."
ROLES = {"\\sent": "sent", "\\trash": "trash", "\\drafts": "drafts", "\\junk": "junk", "\\archive": "archive", "\\all": "all"}
NAMES = {"sent": "sent", "sent items": "sent", "sent messages": "sent", "sent mail": "sent", "trash": "trash", "deleted items": "trash", "deleted messages": "trash",
         "drafts": "drafts", "junk": "junk", "spam": "junk", "archive": "archive"}
STRANGE = ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError      # what odd answers may lead to


def say(state, text):
    planpi.replace(STATE + "/status", None, f"state: {state}\ntext: {text}\n")


def tell(good, text):
    planpi.append(STATE + "/said", ("ok " if good else "wrong ") + mailtext.HIDDEN.sub(" ", text)[:400] + "\n")


def wanted():
    """Whether Mail, which has started this, still runs."""
    with open(f"/proc/{os.getpid()}/parent") as f:
        return f.read().strip() != "0"


def read_info(path):
    out = {}
    try:
        with open(path) as f:
            for line in f.read().split("\n"):
                name, colon, value = line.partition(": ")
                if colon:
                    out[name] = value
    except (OSError, UnicodeError):
        pass
    return out


class Folder:
    def __init__(self, name, raw, role):
        self.name, self.raw, self.role = name, raw, role
        self.path = f"{BOXES}/{name}"
        self.infos = None                       # number: the lines of its file info

    def load(self, validity):
        """What is here from the last time, if the server still means the same with its numbers."""
        file = self.path + "/.validity"
        try:
            with open(file) as f:
                same = f.read() == validity
        except OSError:
            same = False
        if not same:
            shutil.rmtree(self.path, ignore_errors=True)
            os.makedirs(self.path)
            with open(file, "w") as f:
                f.write(validity)
        self.infos = {int(n): read_info(f"{self.path}/{n}/info") for n in os.listdir(self.path) if n.isdigit()}

    def write(self, number):
        os.makedirs(f"{self.path}/{number}", exist_ok=True)
        planpi.replace(f"{self.path}/{number}/info", None, "".join(f"{k}: {v}\n" for k, v in self.infos[number].items()))

    def forget(self, number):
        self.infos.pop(number, None)
        shutil.rmtree(f"{self.path}/{number}", ignore_errors=True)

    def has_text(self, number):
        return os.path.exists(f"{self.path}/{number}/body")


class Mail:
    def __init__(self, server, account):
        self.server, self.account = server, account
        self.folders, self.now, self.looked = {}, None, {}
        self.can = b" ".join(got[0] for got in server.ask("CAPABILITY")).upper().split()
        self.zone = account["zone"]
        self.list_folders()
        if not self.zone:
            self.zone = self.find_zone()

    # ---- folders ----
    def list_folders(self):
        for got in self.server.ask("LIST", '""', '"*"'):
            words = mailtext.tree(got)
            if len(words) < 5 or words[1].upper() != b"LIST" or not isinstance(words[4], bytes) or len(self.folders) >= 200:
                continue
            flags, raw = [mailtext.text_of(f).lower() for f in words[2]], words[4]
            if "\\noselect" in flags or "\\nonexistent" in flags:
                continue
            shown = mailtext.HIDDEN.sub(" ", mailtext.folder_name(raw.decode("ascii", "replace")))
            if words[3]:
                shown = shown.replace(words[3].decode(), "/")
            if shown.upper() == "INBOX":
                shown = "INBOX"
            name = first = mailtext.safe_name(shown) or "folder"
            for n in range(2, 300):
                if name not in self.folders:
                    break
                name = f"{first} {n}"
            role = "inbox" if shown == "INBOX" else next((ROLES[f] for f in flags if f in ROLES), "")
            self.folders[name] = Folder(name, raw, role)
        has = {f.role for f in self.folders.values()}
        for f in self.folders.values():         # older servers don't say what a folder is for
            role = NAMES.get(re.sub(r"(?i)^inbox-|^\[[^\]]*\]-", "", f.name).lower())
            if not f.role and role and role not in has:
                f.role = role
                has.add(role)
        for name in os.listdir(BOXES):
            if name not in self.folders:
                shutil.rmtree(f"{BOXES}/{name}", ignore_errors=True)
        self.write_folders()

    def write_folders(self):
        order = ["inbox", "drafts", "sent", "archive", "junk", "trash", "all", ""]
        planpi.replace(STATE + "/folders", None, "".join(f"{f.name}\t{f.role}\n" for f in sorted(self.folders.values(), key=lambda f: (order.index(f.role), f.name.lower()))))

    def role(self, role):
        return next((f for f in self.folders.values() if f.role == role), None)

    def select(self, folder):
        """Goes to a folder; returns how many messages it has. Nothing is marked as read by that."""
        self.now, count, validity = None, 0, ""
        for got in self.server.ask("SELECT", folder.raw):
            m = re.match(rb"\* (\d{1,9}) EXISTS", got[0])
            count = int(m.group(1)) if m else count
            m = re.search(rb"UIDVALIDITY (\d+)", got[0])
            validity = m.group(1).decode() if m else validity
        self.now = folder
        if folder.infos is None:
            folder.load(f"{self.account['user']} {validity} 4")     # 4: with "page", "inside" and "bcc" in info
        return count

    def go(self, folder):
        if self.now is not folder:
            self.select(folder)

    def fetch(self, numbers, what, by_place=False):
        """Yields the fields of each message."""
        for got in self.server.ask(("" if by_place else "UID ") + f"FETCH {numbers} ({what})"):
            try:
                f = mailtext.fields(got)
                number = int(f["UID"])
            except STRANGE:
                continue
            yield number, f

    def look(self, folder):
        """Makes the files the same as what the server has."""
        count = self.select(folder)
        there = {}
        if count:
            for number, f in self.fetch(f"{max(1, count - MOST + 1)}:{count}", "UID FLAGS", True):
                flags = {mailtext.text_of(x).lower() for x in f.get("FLAGS") or ()}
                if "\\deleted" not in flags:
                    there[number] = "yes" if "\\seen" in flags else "no", "yes" if "\\answered" in flags else "no"
        for number in [n for n in folder.infos if n not in there]:
            folder.forget(number)
        for number, info in folder.infos.items():
            if (info.get("seen"), info.get("answered")) != there[number]:
                info["seen"], info["answered"] = there[number]
                folder.write(number)
        new = sorted((n for n in there if n not in folder.infos), reverse=True)
        for i in range(0, len(new), 20):
            for number, f in self.fetch(",".join(map(str, new[i:i + 20])), "UID INTERNALDATE BODYSTRUCTURE BODY.PEEK[HEADER.FIELDS (FROM REPLY-TO TO CC BCC SUBJECT DATE MESSAGE-ID REFERENCES IN-REPLY-TO)]"):
                if number in there and number not in folder.infos:
                    folder.infos[number] = self.info(f, *there[number])
                    folder.write(number)
        self.looked[folder.name] = time.ticks_ms()

    def info(self, f, seen, answered):
        """What the file info says of a message."""
        out = {"from": "nobody", "address": "", "subject": "", "date": "", "seen": seen, "answered": answered}
        try:
            head = mailtext.headers(next((v for k, v in f.items() if k.startswith("BODY[HEADER") and isinstance(v, bytes)), b""))
            out["from"], out["address"] = mailtext.sender(head.get("from", ""))
            out["subject"] = mailtext.plain(head.get("subject", ""), 300)
            out["date"] = mailtext.date(head.get("date", "")) or mailtext.date(mailtext.text_of(f.get("INTERNALDATE")))
            for name in "to", "cc", "bcc", "reply-to":
                if head.get(name):
                    out[name] = mailtext.people(head[name])
            for name in "message-id", "references", "in-reply-to":
                if head.get(name):
                    out[name] = " ".join(re.findall(r"<[!-;=?-~]+>", head[name])[-20:])
            all = mailtext.parts(f.get("BODYSTRUCTURE"))
            text, files = mailtext.chosen(all)
            for name, p in ("text", text), ("page", mailtext.page(all)):
                if p:
                    out[name] = " ".join((p.number, re.sub(r"\s", "", p.encoding) or "7bit", str(p.size), p.kind.replace(" ", ""), re.sub(r"\s", "", p.charset)))
            inside = [p for p in all if p.ident and p.kind.startswith("image/")]
            for i, p in enumerate(inside[:50]):
                out[f"inside {i + 1}"] = f"{p.number} {re.sub(r'[^a-z0-9-]', '', p.encoding) or '7bit'} {p.size} {p.ident}"
            for i, p in enumerate(files[:50]):
                out[f"file {i + 1}"] = f"{p.number} {re.sub(r'[^a-z0-9-]', '', p.encoding) or '7bit'} {p.size} {p.name}"
        except STRANGE:
            pass                                # as much of it as could be understood
        return out

    def get_text(self, folder, number, name="text"):
        """Makes the file body, or with name="page" the file page."""
        file = f"{folder.path}/{number}/{'body' if name == 'text' else name}"
        words = folder.infos[number].get(name, "").split(" ")
        if os.path.exists(file) or name == "page" and len(words) < 4:
            return
        text = ""
        if len(words) > 3:
            self.go(folder)
            part = mailtext.Part(words[0], words[3], words[4] if len(words) > 4 else "", words[1], int(words[2]), "", False)
            for n, f in self.fetch(str(number), f"UID BODY.PEEK[{part.number}]<0.{TEXT}>"):
                data = next((v for k, v in f.items() if k.startswith("BODY[") and isinstance(v, bytes)), None)
                if n == number and data is not None:
                    if name == "page":
                        try:
                            text = mailtext.in_utf8(mailtext.content(data, part.encoding), part.charset)
                        except STRANGE:
                            pass                # then there is only the text
                        continue
                    try:
                        text = mailtext.body(data, part)
                    except STRANGE:
                        text = "(This text can't be read.)\n"
                    if part.size > TEXT:
                        text += "\n(It goes on, but is too long to be shown.)\n"
        planpi.replace(file, None, text)

    def next_text(self):
        """Gets the text of one message that has none yet; returns whether there was one."""
        for folder in self.folders.values():
            for number in sorted(folder.infos or (), reverse=True):
                words = folder.infos[number].get("text", "").split(" ")
                if not folder.has_text(number) and (len(words) < 3 or int(words[2]) <= AT_ONCE):
                    self.get_text(folder, number)
                    return True
        return False

    def find_zone(self):
        """The time zone in the newest message that the user has sent; or that of the server, if it isn't just UTC."""
        for role, item, what in ("sent", "BODY[HEADER", "BODY.PEEK[HEADER.FIELDS (DATE)]"), ("inbox", "INTERNALDATE", "INTERNALDATE"):
            folder = self.role(role)
            count = self.select(folder) if folder else 0
            for _, f in self.fetch(str(count), "UID " + what, True) if count else ():
                zone = mailtext.zone(next((mailtext.text_of(v) for k, v in f.items() if k.startswith(item)), ""))
                if zone and (role == "sent" or zone != "+0000"):
                    return zone
        return None

    # ---- orders ----
    def message(self, number, name):
        folder = self.folders.get(name)
        if not folder or not number.isdigit() or int(number) not in (folder.infos or ()):
            raise Refused("that message isn't there any more")
        return folder, int(number)

    def mark(self, folder, number, flag, on, name=None):
        self.go(folder)
        self.server.ask(f"UID STORE {number} {'+' if on else '-'}FLAGS.SILENT ({flag})")
        if name:
            folder.infos[number][name] = "yes" if on else "no"
            folder.write(number)

    def do(self, order):
        what, _, rest = order.partition(" ")
        if what == "look":
            if rest in self.folders:
                self.look(self.folders[rest])
        elif what in ("open", "read", "unread", "delete"):
            folder, number = self.message(*rest.split(" ", 1))
            if what == "open":
                self.get_text(folder, number)
                self.get_text(folder, number, "page")
            if what == "delete":
                self.delete(folder, number)
            elif (folder.infos[number].get("seen") == "yes") != (what != "unread"):
                self.mark(folder, number, "\\Seen", what != "unread", "seen")
        elif what == "pictures":
            self.pictures(*self.message(*rest.split(" ", 1)))
        elif what == "files":
            self.get_files(*self.message(*rest.split(" ", 1)))
        elif what == "save":
            part, number, name = rest.split(" ", 2)
            self.save(*self.message(number, name), part)
        elif what == "send":
            self.outbox()

    def delete(self, folder, number):
        """Into the trash; from there, for good."""
        trash = self.role("trash")
        self.go(folder)
        if trash and trash is not folder:
            if b"MOVE" in self.can:
                self.server.ask(f"UID MOVE {number}", trash.raw)
                return folder.forget(number)
            self.server.ask(f"UID COPY {number}", trash.raw)
        self.remove(folder, number)

    def remove(self, folder, number):
        """For good."""
        self.go(folder)
        self.server.ask(f"UID STORE {number} +FLAGS.SILENT (\\Deleted)")
        if b"UIDPLUS" in self.can:              # else it only stays marked: EXPUNGE alone would take others with it
            self.server.ask(f"UID EXPUNGE {number}")
        folder.forget(number)

    def get_part(self, folder, number, part, encoding, name, to):
        """A part of a message as a file, in pieces."""
        self.go(folder)
        rest, at = b"", 0
        with open(to, "wb") as out:
            while True:
                data = None
                for n, f in self.fetch(str(number), f"UID BODY.PEEK[{part}]<{at}.{PIECE}>"):
                    if n == number:
                        data = next((v for k, v in f.items() if k.startswith("BODY[") and isinstance(v, bytes)), data)
                if data is None and not at:
                    raise Refused(f"the server doesn't give {name}")
                data = data or b""
                at += len(data)
                last = len(data) < PIECE or at > LARGEST
                if encoding == "base64":        # only whole groups of 4
                    rest += re.sub(rb"[^A-Za-z0-9+/]", b"", data)
                    cut = len(rest) if last else len(rest) // 4 * 4
                else:                           # "=" and what belongs to it stay together
                    rest += data
                    cut = len(rest) if last or encoding != "quoted-printable" else rest.rfind(b"\n") + 1
                out.write(mailtext.content(rest[:cut], encoding))
                rest = rest[cut:]
                if last:
                    break

    def pictures(self, folder, number):
        """Those inside of a message; an empty file for one that can't be had."""
        left = LARGEST
        for i in range(1, 51):
            words = folder.infos[number].get(f"inside {i}", "").split(" ", 3)
            file = f"{folder.path}/{number}/inside-{i}"
            if len(words) < 4 or os.path.exists(file):
                continue
            left -= int(words[2])
            whole = STATE + "/download"
            try:
                if left < 0:
                    raise Refused("too large")
                self.get_part(folder, number, words[0], words[1], "a picture", whole)
            except (Refused,) + STRANGE:
                open(whole, "wb").close()
            os.rename(whole, file)

    def get_files(self, folder, number):
        """All attachments, and the text: for a message that is written with them. The folder is there only when all are in it."""
        self.get_text(folder, number)
        place, new = f"{folder.path}/{number}/files", STATE + "/files"
        shutil.rmtree(place, ignore_errors=True)
        shutil.rmtree(new, ignore_errors=True)
        os.mkdir(new)
        names, left = set(), MOST_FILES
        try:
            for i in range(1, 51):
                words = folder.infos[number].get(f"file {i}", "").split(" ", 3)
                if len(words) < 4:
                    break
                name = mailtext.other_name(mailtext.safe_name(words[3]) or "file", names)
                say("on", f"Getting {name}...")
                self.get_part(folder, number, words[0], words[1], name, f"{new}/{name}")
                left -= os.stat(f"{new}/{name}").st_size
                if left < 0:
                    raise Refused(f"the attachments are too large to go with a message: more than {MOST_FILES >> 20} MB")
            os.rename(new, place)
        finally:
            shutil.rmtree(new, ignore_errors=True)
            say("on", "Connected")

    def save(self, folder, number, key):
        """An attachment, in pieces."""
        words = folder.infos[number].get("file " + key, "").split(" ", 3)
        if len(words) < 4:
            raise Refused("that attachment isn't there")
        part, encoding, size, name = words[0], words[1], int(words[2]), mailtext.safe_name(words[3]) or "file"
        if size > LARGEST:
            raise Refused(f"{name} is too large: {size >> 20} MB")
        whole = STATE + "/download"
        try:
            self.get_part(folder, number, part, encoding, name, whole)
            os.makedirs(STATE + "/saved", exist_ok=True)
            os.rename(whole, f"{STATE}/saved/{key} {number} {folder.name}")
        except UnicodeError:
            raise Refused(f"{name} can't be read") from None
        finally:
            if os.path.exists(whole):
                os.remove(whole)

    def outbox(self):
        for name in sorted(os.listdir(OUTBOX)):
            if name[0] == "." or name.rpartition(".")[2] in ("going", "unsent", "wrong", "new", "files"):
                continue
            path = f"{OUTBOX}/{name}"
            os.rename(path, path + ".going")        # if all ends in the middle of it, it isn't tried again: it must not go twice
            saved = False
            try:
                saved = self.send(path + ".going")
            except (Refused, OSError) as e:
                if not os.path.exists(path + ".going"):     # it was sent, and only what comes after that went wrong
                    shutil.rmtree(path + ".files", ignore_errors=True)
                    raise
                os.rename(path + ".going", path + ".unsent")
                planpi.replace(path + ".wrong", None, f"{str(e)[:1].upper()}{str(e)[1:]}.\n")
                tell(False, f"Not sent: {e}.")
            if saved:
                self.look(saved)

    def send(self, path):
        try:
            with open(path) as f:
                head, _, text = f.read().partition("\n\n")
        except (OSError, UnicodeError):
            raise Refused("there is no such message to send") from None
        values = {}
        for line in head.split("\n"):
            key, colon, value = line.partition(":")
            if colon:
                values[key.strip().lower()] = value.strip()
        try:
            to, cc, bcc = (mailtext.addresses(values.get(k, "")) for k in ("to", "cc", "bcc"))
        except ValueError as e:
            raise Refused(str(e)) from None
        everybody = list(dict.fromkeys(a for _, a in to + cc + bcc))
        if values.get("draft") == "yes":
            return self.save_draft(path, values, to, cc, bcc, text)
        if not everybody:
            raise Refused("it says to nobody")
        if len(everybody) > 100:
            raise Refused("these are more than 100 addresses")
        files = self.attachments(path[:-len(".going")] + ".files")
        user = self.account["user"]
        data = mailtext.compose([(self.account["name"], user)], to, cc, values.get("subject", ""), text, mailtext.dated(time.localtime(), self.zone),
                                os.urandom(12).hex(), values.get("reply", ""), values.get("references", ""))
        if files:
            data = mailtext.Long(data, files, "planpi-" + os.urandom(18).hex())
        smtp = Smtp(self.account)
        try:
            smtp.send(user, everybody, data)
        finally:
            smtp.close()
        os.remove(path)                         # at once, whatever comes now
        note = ""
        if files:
            say("on", "Sent. Putting a copy into the folder...")
        sent = self.role("sent")
        if sent and "gmail" not in self.account["imap"]:        # Google keeps a copy by itself
            try:
                self.server.ask("APPEND", sent.raw, "(\\Seen)", data)
            except Refused as e:
                note = f", but there is no copy in {sent.name}: {e}"
        shutil.rmtree(path[:-len(".going")] + ".files", ignore_errors=True)
        self.drop_draft(values)
        if values.get("answers"):
            try:
                self.mark(*self.message(*values["answers"].split(" ", 1)), "\\Answered", True, "answered")
            except (Refused, TypeError, ValueError):
                pass
        tell(True, "Sent to " + ", ".join(everybody[:5]) + (f" and {len(everybody) - 5} more" if len(everybody) > 5 else "") + note)

    def save_draft(self, path, values, to, cc, bcc, text):
        """Puts it into the folder for drafts, on the server: so it is there for other programs, too. Returns the folder."""
        files = self.attachments(path[:-len(".going")] + ".files")
        data = mailtext.compose([(self.account["name"], self.account["user"])], to, cc, values.get("subject", ""), text, mailtext.dated(time.localtime(), self.zone),
                                os.urandom(12).hex(), values.get("reply", ""), values.get("references", ""), bcc)
        if files:
            data = mailtext.Long(data, files, "planpi-" + os.urandom(18).hex())
        folder = self.role("drafts")
        if not folder:
            if "Drafts" in self.folders:
                raise Refused("the folder Drafts is for something else")
            self.server.ask("CREATE", b"Drafts")
            folder = self.folders["Drafts"] = Folder("Drafts", b"Drafts", "drafts")
            self.write_folders()
        self.server.ask("APPEND", folder.raw, "(\\Seen \\Draft)", data)
        os.remove(path)
        shutil.rmtree(path[:-len(".going")] + ".files", ignore_errors=True)
        self.drop_draft(values)                 # only now: until then the older one is all there is
        tell(True, f"Saved in {folder.name}")
        return folder

    def drop_draft(self, values):
        """The draft that this message was before."""
        try:
            folder, number = self.message(*values.get("replaces", "").split(" ", 1))
            if folder.role == "drafts":         # nothing else is ever deleted by this
                self.remove(folder, number)
        except (Refused, TypeError, ValueError):
            pass

    def attachments(self, folder):
        """[(path, name, size)]"""
        if not os.path.isdir(folder):
            return []
        out = [(f"{folder}/{n}", n, os.stat(f"{folder}/{n}").st_size) for n in sorted(os.listdir(folder)) if os.path.isfile(f"{folder}/{n}")]
        size = sum(f[2] for f in out)
        if size > MOST_FILES:
            raise Refused(f"the attachments are too large: {size / (1 << 20):.1f} MB, and {MOST_FILES >> 20} MB can go")
        return out

    def run(self):
        say("on", "Connected")
        self.outbox()
        due = 0
        while wanted():
            orders = planpi.take(STATE + "/do") or ""
            for order in orders.split("\n"):
                if order.strip():
                    try:
                        self.do(order.strip())
                    except Refused as e:
                        tell(False, f"{str(e)[:1].upper()}{str(e)[1:]}.")
                    except STRANGE:
                        tell(False, f"That couldn't be done: {order.split(' ')[0]}")
            if time.ticks_diff(time.ticks_ms(), due) >= 0 or due == 0:
                inbox = self.role("inbox")
                if inbox:
                    self.look(inbox)
                if self.now is not inbox or not inbox:
                    self.server.ask("NOOP")
                say("on", "Looked at " + time.strftime("%H:%M"))
                due = time.ticks_add(time.ticks_ms(), EVERY * 1000) or 1
            if not self.next_text():
                if not planpi.changes(STATE + "/do"):
                    planpi.wait_change(STATE + "/do", 0, 1)


# ---- sending ----
class Smtp:
    def __init__(self, account):
        self.account, self.s, self.rest = account, None, b""
        problem, unsafe = None, None
        for name in account["smtp"].split():
            host, _, port = name.partition(":")
            for port, plain_first in ((int(port), False), (int(port), True)) if port else ((465, False), (587, True)):
                try:
                    self.connect(host, port, plain_first)
                    return self.login(name)
                except ssl.SSLCertVerificationError as e:
                    unsafe = f"the server can't prove that it is {host}, so it doesn't get the password ({e})"
                except (OSError, ssl.SSLError) as e:
                    problem = problem or f"{name} doesn't answer ({e})"
                self.close()
        raise Refused("it wasn't sent: " + (unsafe or problem or "no server to send with is known"))

    def connect(self, host, port, plain_first):
        """Encrypted from the start, or, as at port 587, after STARTTLS; never without."""
        self.rest, self.s = b"", socket.create_connection((host, port), 20)
        self.raw = self.s
        context = ssl.create_default_context()
        if plain_first:
            self.ask(None, 220)
            if not re.search(rb"(?im)^250[ -]STARTTLS\s*$", self.ask("EHLO localhost", 250)):
                raise OSError("it doesn't offer encryption")
            self.ask("STARTTLS", 220)
            if self.rest:
                raise OSError("it says something before the encryption begins")     # somebody in between may have put it there
        self.s = context.wrap_socket(self.s, server_hostname=host)
        if not plain_first:
            self.ask(None, 220)
        self.can = self.ask("EHLO localhost", 250).upper()

    def ask(self, line, *right):
        """Says a line, and returns the answer, if its number is one of these."""
        if line is not None:
            self.s.sendall(line.encode() + b"\r\n")
        out = b""
        while True:
            while b"\n" not in self.rest:
                if len(self.rest) + len(out) > 65536:
                    raise OSError("the server says too much")
                data = self.s.recv(4096)
                if not data:
                    raise OSError("the server has ended the connection")
                self.rest += data
            got, _, self.rest = self.rest.partition(b"\n")
            out += got + b"\n"
            if got[3:4] != b"-":
                break
        if not got[:3].isdigit():
            raise OSError("this is no mail server")
        if int(got[:3]) not in right:
            raise Refused(mailtext.plain(re.sub(r"(?m)^\d{3}[ -]([245]\.\d+\.\d+ )?", "", out.decode("utf-8", "replace")), 200))
        return out

    def login(self, name):
        user, password = self.account["user"], self.account["password"]
        coded = lambda text: b2a_base64(text.encode()).decode().strip()
        try:
            if re.search(rb"(?m)^250[ -]AUTH[ =].*\bPLAIN\b", self.can):
                self.ask("AUTH PLAIN " + coded(f"\0{user}\0{password}"), 235)
            else:
                self.ask("AUTH LOGIN", 334)
                self.ask(coded(user), 334)
                self.ask(coded(password), 235)
        except Refused as e:
            raise Refused(f"it wasn't sent: {name} doesn't take this address and password: {e}") from None

    def send(self, sender, to, data):
        most = re.search(rb"(?m)^250[ -]SIZE (\d{1,12})\s*$", self.can)
        if most and 0 < int(most.group(1)) < len(data):
            raise Refused(f"it wasn't sent: with its attachments it has {len(data) / (1 << 20):.1f} MB, and the server takes only {int(most.group(1)) / (1 << 20):.1f} MB")
        try:
            self.ask(f"MAIL FROM:<{sender}>" + (f" SIZE={len(data)}" if most else ""), 250)
            for address in to:
                try:
                    self.ask(f"RCPT TO:<{address}>", 250, 251, 252)
                except Refused as e:
                    raise Refused(f"it was sent to nobody, as the server doesn't take {address}: {e}") from None
            self.ask("DATA", 354)
        except OSError as e:
            raise Refused(f"it wasn't sent: {e}") from None
        try:
            done, told = 0, time.ticks_ms()
            for piece in (data,) if isinstance(data, bytes) else data:
                self.s.sendall(re.sub(rb"(?m)^\.", b"..", piece))
                done += len(piece)
                if time.ticks_diff(time.ticks_ms(), told) > 500:
                    told = time.ticks_ms()
                    say("on", f"Sending: {100 * done // len(data)}%")
            self.raw.settimeout(120)            # it may look at it for a while
            self.s.sendall(b".\r\n")
            self.ask(None, 250)
        except OSError as e:
            raise Refused(f"the connection broke at the end ({e}). Maybe it was sent: look before you send it again") from None

    def close(self):
        if self.s:
            try:
                self.s.close()
            except OSError:
                pass
            self.s = None


def work(account):
    problem, unsafe, server = None, None, None
    for name in account["imap"].split():
        host, _, port = name.partition(":")
        say("trying", f"Connecting to {name}...")
        try:
            server = Server(host, int(port or 993), max(TEXT, PIECE) + 1024)
            break
        except ssl.SSLCertVerificationError as e:
            unsafe = f"The server can't prove that it is {host}, so it doesn't get the password ({e})"
        except ssl.SSLError as e:
            unsafe = unsafe or f"No encrypted connection with {name}, so it doesn't get the password ({e})"
        except (OSError, ValueError) as e:
            problem = problem or f"{name} doesn't answer ({e})."
    if not server:
        raise OSError(unsafe or problem or "which server?")
    account["imap"] = name                      # the one that was there
    say("trying", f"{name} is there. Logging in...")
    try:
        server.ask("LOGIN", account["user"].encode(), account["password"].encode())
    except Refused as e:
        raise Refused(f"The server doesn't take this address and password: {e}") from None
    planpi.replace(STATE + "/server", None, name + "\n")
    Mail(server, account).run()


def main():
    if "--help" in sys.argv:
        sys.exit(print(__doc__))
    try:
        account = {key: input().strip() if key != "password" else input() for key in ("imap", "smtp", "user", "password", "name", "zone")}
    except EOFError:
        sys.exit(__doc__)
    if not mailtext.ADDRESS.match(account["user"]):
        return say("refused", "That is no mail address.")
    while wanted():
        try:
            work(account)
        except Refused as e:                    # not again: some servers lock an account after a few
            return say("refused", str(e))
        except (OSError, MemoryError) + STRANGE as e:
            text = str(e) or "there is no connection"
            say("waiting", f"{text[:1].upper()}{text[1:]} {LATER}")
        for _ in range(EVERY):
            if not wanted():
                return
            time.sleep(1)


if __name__ == "__main__":
    main()
