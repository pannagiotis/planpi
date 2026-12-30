"""Mail: reads, answers and sends your mail.

    mail.py                     the window
    mail.py ann@example.com     a new message to her

Everything is files: a folder for each message, /home/mail/boxes/INBOX/123, with "info" and "body"; what is to be sent, in
/home/mail/outbox. /bin/maild.py, a limited program, talks to the servers. /bin/mailpage.py, one that may do nothing but read
mail, makes a picture of those that are pages (HTML). Only if the user wants to see the pictures in one, /bin/mailget.py gets them:
it has the network, but can't read mail. The account is in /home/mail/account."""
import os
import re
import select
import shutil
import sys
import time
from html import unescape
from urllib.parse import urlsplit

import mailtext
import notice
import planpi
from choosing import choose, free_name, size_of
from editing import ctrl
from mailaccount import advice, load, senders, servers
from panes import Body, Pointer
from saving import explain, move
from window import Event, Window, dialog

HOME = "/home/mail"
ATTACHED = HOME + "/attached"                   # a folder for each message being written that has files from another one
BOXES, STATE, OUTBOX, ACCOUNT = HOME + "/boxes", HOME + "/state", HOME + "/outbox", HOME + "/account"
PICTURES, PAINTED = HOME + "/pictures", HOME + "/drawn"         # from the net; made by mailpage.py
SIDE, BAR, LIST = 150, 38, 170                  # width of the folders; height of the buttons and of the list
TITLES = {"INBOX": "Inbox"}
SHOW = "/home/settings/mail"                    # "show: text", if pages are wanted only as text
MOST_FILES = 18 << 20                           # bytes: maild takes no more with one message
MOST_DRAWN, PATIENCE = 3 << 20, 15000           # of a page: characters of its drawing, and ms until it must be there
FILES = "pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "odt", "txt", "csv", "zip", "jpg", "jpeg", "png", "gif", "html", "htm", "js", "exe"     # no sites
DRAWN = "text ", "hand ", "fill ", "new"        # what may be in it, and "picture", if it is one of these:
PAINTING = re.compile(r"picture -?\d+ -?\d+ \d+ \d+ ([ps]\d+-(\d+)x(\d+)-[0-9a-fx-]+\.ppm)$")


def order(text):
    planpi.append(STATE + "/do", text + "\n")


def file_text(path, most=1 << 20):
    try:
        with open(path) as f:
            return f.read(most)
    except (OSError, UnicodeError):
        return None


# ---- a new message ----
class Writing:
    """The window of a message that is being written, a program of its own. values: to, cc, bcc, subject, reply, references, answers;
    replaces: the draft that this is, NUMBER FOLDER; files: a folder with attachments, which is deleted at the end; note: to say first."""

    def __init__(self, values, text=""):
        self.brought, note = values.pop("files", None), values.pop("note", "")
        self.values = values
        self.names = ["to", "cc"] + (["bcc"] if values.get("bcc") else []) + ["subject"]      # nobody should be hidden from who writes
        self.top = 10 + 32 * len(self.names)
        self.w = w = Window(values.get("subject") or "New message", width=640, height=460)
        for i, name in enumerate(self.names):
            w.add("text", "t " + name, name[0].upper() + name[1:], x=12, y=13 + 32 * i, color="blue")
            w.add("field", name, values.get(name, ""), x=80, y=8 + 32 * i, width=-12, height=26)
        self.text = Body(w.add("page", "text", x=0, y=self.top, width=0, height=-64, background="white", menu="Cut|Copy|Paste|Select all"), text)
        w.add("button", "attach", "Attach...", x=12, y=-36, width=92, height=28)
        w.add("button", "draft", "Save draft", x=112, y=-36, width=100, height=28)
        w.add("text", "note", note, x=12, y=-58, width=-12, height=16, color="grey")
        w.add("button", "send", "Send", x=-204, y=-36, width=92, height=28)
        w.add("button", "cancel", "Cancel", x=-104, y=-36, width=92, height=28)
        w.set(focus="text" if values.get("to") and values.get("subject") else "to")
        self.pointer, self.sent, self.draft = Pointer(), None, False     # draft: it isn't being sent, but saved
        self.files, self.folder = [], "/home"   # what goes with it: (path, size)
        if self.brought:
            self.files = [(f"{self.brought}/{n}", os.stat(f"{self.brought}/{n}").st_size) for n in sorted(os.listdir(self.brought))]
        self.first = self.now()
        self.show_files()

    def now(self):
        """All that would be lost."""
        return [self.w[n].text.strip() for n in self.names], "\n".join(self.text.lines), list(self.files)

    def size(self):
        width, height = self.w.size()
        self.text.resize(width, height - self.top - (32 if self.files else 0) - 64)

    # ---- what goes with it ----
    def attach(self):
        path = choose("Attach a file", "Attach", self.folder)
        if not path:
            return
        self.folder = os.path.dirname(path)
        try:
            size = os.stat(path).st_size
            with open(path, "rb"):
                pass
        except OSError as e:
            return self.note(f"{os.path.basename(path)}: {e.strerror or e}", "red")
        if path in [p for p, _ in self.files]:
            return
        if sum(s for _, s in self.files) + size > MOST_FILES:
            return self.note(f"Too large: at most {MOST_FILES >> 20} MB", "red")
        self.files.append((path, size))
        self.note("")
        self.show_files()

    def show_files(self):
        w = self.w
        for name in "t files", "files", "drop":
            try:
                w[name].remove()
            except KeyError:
                pass
        if self.files:
            names = [os.path.basename(p) for p, _ in self.files]
            w.add("text", "t files", "Files", x=12, y=self.top + 3, color="blue")
            w.add("text", "files", ", ".join(f"{n} ({size_of(s)})" for n, (_, s) in zip(names, self.files)), x=80, y=self.top + 3, width=-116, height=16)
            w.add("button", "drop", "Remove", x=-108, y=self.top - 2, width=96, height=26, drop="|".join(n.replace("|", "-") for n in names))
        w["text"].set(y=self.top + (32 if self.files else 0))
        self.size()

    def copy_files(self):
        """For maild, which can't read them where they are; and so that they go as they are now."""
        folder = self.sent + ".files"
        os.mkdir(folder)
        names = set()
        for path, _ in self.files:
            name = mailtext.other_name(mailtext.safe_name(os.path.basename(path)) or "file", names)
            with open(path, "rb") as source, open(f"{folder}/{name}", "wb") as out:
                while True:
                    data = source.read(65536)
                    if not data:
                        break
                    out.write(data)

    def note(self, text, color="grey"):
        if self.w["note"].text != text:
            self.w["note"].set(color=color)
            self.w["note"].text = text

    def send(self, draft=False):
        """draft: it is only saved."""
        fields, text, _ = self.now()
        values = dict(self.values, **dict(zip(self.names, fields)))
        try:
            if not sum((mailtext.addresses(values.get(n, "")) for n in ("to", "cc", "bcc")), []) and not draft:
                raise ValueError("To whom?")
        except ValueError as e:                 # also of a draft: what is no address can't be kept on a server
            return self.note(str(e), "red")
        if not draft and not values["subject"] and dialog("Mail", "Send it without a subject?", ("Send", "Cancel")) != "Send":
            return
        if draft:
            values["draft"] = "yes"
        self.draft = draft
        self.sent = f"{OUTBOX}/{time.time_ns()}-{os.getpid()}"
        if self.files:
            try:
                self.copy_files()
            except OSError as e:
                shutil.rmtree(self.sent + ".files", ignore_errors=True)
                self.sent = None
                return self.note(f"The files can't be sent: {e.strerror or e}", "red")
        planpi.replace(self.sent + ".new", None, "".join(f"{k}: {mailtext.HIDDEN.sub(' ', v)}\n" for k, v in values.items() if v) + "\n" + text)
        os.rename(self.sent + ".new", self.sent)
        order("send")
        self.w["draft" if draft else "send"].text = "Saving..." if draft else "Sending..."
        self.note("" if reading() else "It is saved when Mail is connected." if draft else "It goes when Mail is connected.")

    def look(self):
        """What has become of it. Returns whether it was sent."""
        if os.path.exists(self.sent) or os.path.exists(self.sent + ".going"):
            if self.files and not self.draft and os.path.exists(self.sent + ".going"):
                text = load(STATE + "/status").get("text", "")
                self.note(text if text.startswith("Sending") else "Sending...")
            return False
        wrong = file_text(self.sent + ".wrong")
        if wrong is None:
            return not os.path.exists(self.sent + ".unsent")
        for end in ".wrong", ".unsent":
            if os.path.exists(self.sent + end):
                os.remove(self.sent + end)
        shutil.rmtree(self.sent + ".files", ignore_errors=True)
        self.sent = None
        self.note("")
        self.w["send"].text, self.w["draft"].text = "Send", "Save draft"
        dialog("Mail", wrapped(wrong.strip()))
        return False

    def may_close(self):
        if self.sent:
            if os.path.exists(self.sent):           # nobody has taken it yet
                never = "Don't save" if self.draft else "Don't send"
                said = dialog("Mail", f"It hasn't been {'saved' if self.draft else 'sent'} yet. {'Save' if self.draft else 'Send'} it later, when Mail is connected?", ("Later", never, "Go back"))
                if said not in ("Later", never):
                    return False
                if said == never and os.path.exists(self.sent):
                    os.remove(self.sent)
                    shutil.rmtree(self.sent + ".files", ignore_errors=True)
            return True
        if self.now() == self.first:
            return True
        said = dialog("Mail", "Keep what you have changed?" if self.values.get("replaces") else "Keep this message as a draft?", ("Save draft", "Throw away", "Go on writing"))
        if said == "Save draft":
            self.send(draft=True)               # and the window closes when that is done
        return said == "Throw away"

    def events(self):
        """Like those of the window; but a click on its x only asks to close it."""
        while True:
            seen = planpi.changes(self.w.folder)
            if not seen:
                return
            events = self.w.poll()
            yield from events
            if not events and planpi.wait_change(self.w.folder, seen, 0.5) == seen:
                yield Event("tick")

    def run(self):
        try:
            self.work()
        finally:
            if self.brought:
                shutil.rmtree(self.brought, ignore_errors=True)

    def work(self):
        self.text.draw()
        for e in self.events():
            if self.sent and self.look():
                return self.w.close()
            if e.kind == "tick":
                continue
            if e.kind == "close" or e.kind == "click" and e.name == "cancel" or e.kind == "key" and e.values[0] == 27:
                if self.may_close():
                    return self.w.close()
            elif e.kind == "resize":
                self.size()
            elif self.sent:
                continue
            elif e.kind == "click" and e.name == "send":
                self.send()
            elif e.kind == "click" and e.name == "draft" or e.kind == "key" and e.values[0] == ctrl("S"):
                self.send(draft=True)
            elif e.kind == "click" and e.name == "attach":
                self.attach()
            elif e.kind == "menu" and e.name == "drop":
                del self.files[e.values[0]:e.values[0] + 1]
                self.show_files()
            elif e.kind == "key":
                self.text.handle(e.values[0])
                self.text.show_cursor()
            else:
                mouse(self.text, self.pointer, e, ("X", "C", "V", "A"))
            self.text.draw()


def mouse(text, pointer, e, menu):
    if e.kind == "press":
        pointer.press(text, *e.values)
    elif e.kind == "drag":
        pointer.drag(text, *e.values)
    elif e.kind == "wheel":
        text.top = text.step(text.top, 3 * e.values[0])
    elif e.kind == "menu" and e.name == "text":
        text.handle(ctrl(menu[e.values[0]]))


def wrapped(text):
    lines = [""]
    for word in text.split(" "):
        if len(lines[-1]) + len(word) > 60:
            lines.append("")
        lines[-1] = (lines[-1] + " " + word).strip()
    return "\n".join(lines)


def reading():
    """Whether the window with the mail is open: maild is started by it."""
    return any(t[1] == "maild.py" for t in planpi.tasks())


def fresh(folder):
    """An empty folder."""
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder, exist_ok=True)


def right_size(path, width, height):
    """Whether this is a picture as the desktop wants it: mailpage.py has made it, of what came from anybody."""
    try:
        with open(path, "rb") as f:
            m = re.match(rb"P6\s(\d+) (\d+)\s255\s", f.read(32))
        return bool(m) and (int(m.group(1)), int(m.group(2))) == (width, height) and os.stat(path).st_size == len(m.group(0)) + 3 * width * height
    except OSError:
        return False


def link_at(drawing, x, y):
    """(where the link at this place of a drawing leads, what is written there), or None."""
    lines = drawing.split("\n")
    for i in range(len(lines) - 1, -1, -1):     # the later ones are on top
        if lines[i].startswith("hand "):
            words = lines[i].split(" ", 5)
            left, top, wide, high = (int(n) for n in words[1:5])
            if left <= x < left + wide and top <= y < top + high:
                to = words[5] if len(words) > 5 else ""
                said = [lines[k + 1].split(" ", 6)[-1] if lines[k + 1].startswith("text ") else lines[k + 2].split(" ", 6)[-1]
                        for k in range(len(lines) - 2) if lines[k].startswith("hand ") and lines[k].split(" ", 5)[5:] == [to] and lines[k + 1].startswith(("text ", "new"))]
                return to, " ".join(said)
    return None


def pretends(said, host):
    """The name of another site, if the text of a link is just an address, or None. report.pdf is none."""
    m = re.match(r"(https?://)?((?:[a-z0-9-]+\.)+[a-z][a-z]+)\.?(/\S*)?$", said.strip().lower())
    if not m or not m.group(1) and not m.group(3) and m.group(2).rpartition(".")[2] in FILES:
        return None
    name = m.group(2)
    base = name[4:] if name.startswith("www.") else name
    return None if host == base or host.endswith("." + base) else name


def answer(info, text, own, number, folder, all):
    """(what a reply begins with, its text)"""
    to = info.get("reply-to") or mailtext.written(info.get("from", ""), info.get("address", ""))
    cc = []
    if all:
        there = {mailtext.sender(a)[1].lower() for a in mailtext.split(to)} | {own.lower()}
        for one in mailtext.split(info.get("to", "")) + mailtext.split(info.get("cc", "")):
            address = mailtext.sender(one)[1].lower()
            if address not in there:
                there.add(address)
                cc.append(one)
    subject = info.get("subject", "")
    values = {"to": to, "cc": ", ".join(cc), "subject": subject if re.match(r"(?i)re:", subject) else "Re: " + subject,
              "reply": info.get("message-id", ""), "references": info.get("references", "") or info.get("in-reply-to", ""), "answers": f"{number} {folder}"}
    quote = "".join(f">{'' if line[:1] == '>' else ' '}{line}".rstrip() + "\n" for line in text.rstrip("\n").split("\n"))
    return values, f"\n\n{info.get('date', '')}, {info.get('from', '')}:\n{quote}"


def passed_on(info, text):
    """The same for a message that is forwarded."""
    subject = info.get("subject", "")
    head = [("From", mailtext.written(info.get("from", ""), info.get("address", "")))] + [(n, info.get(n.lower(), "")) for n in ("Date", "Subject", "To", "Cc")]
    return ({"subject": subject if re.match(r"(?i)(fwd?|wg):", subject) else "Fwd: " + subject},
            "\n\n---------- Forwarded message ----------\n" + "".join(f"{n}: {v}\n" for n, v in head if v) + "\n" + text)


def again(info, text, number, folder):
    """The same for a draft that is written on."""
    values = {n: info.get(n, "") for n in ("to", "cc", "bcc", "subject", "references")}
    values.update(reply=info.get("in-reply-to", ""), replaces=f"{number} {folder}")
    if "page" in info:
        values["note"] = "Its look will be lost: only the text is kept."
    return values, text.rstrip("\n")


# ---- the mail ----
class Mail:
    def __init__(self):
        self.w = w = Window("Mail", width=860, height=560)
        x = 8
        for name, title, width in ("new", "New", 64), ("reply", "Reply", 70), ("all", "Reply to all", 116), ("forward", "Forward", 80), ("delete", "Delete", 76), ("unread", "Unread", 76):
            w.add("button", name, title, x=x, y=6, width=width, height=26)
            x += width + 6
        w.add("text", "notice", "Test system: don't trust it yet", x=532, y=11, width=-80, height=16, color="red")
        w.add("button", "setup", "Setup", x=-76, y=6, width=68, height=26)
        w.add("list", "folders", x=0, y=BAR, width=SIDE, height=-26)
        w.add("list", "messages", x=SIDE + 2, y=BAR, width=0, height=LIST, columns="190 0 -136", header="From|Subject|Date")
        w.add("text", "head", x=SIDE + 10, y=BAR + LIST + 6, width=-150, height=48)
        self.page = w.add("page", "text", x=SIDE + 2, y=BAR + LIST + 60, width=0, height=-26, background="white", menu="Copy|Select all")
        self.as_text = load(SHOW).get("show") == "text"
        self.drawing = None                     # of the page that is in the window instead of the text
        self.making = None                      # what mailpage.py makes: (its number, what for, the size, since when)
        self.serial, self.views, self.wrong = 0, False, ()
        self.wants, self.hidden = [], 0         # the addresses of pictures on this page; how many aren't shown
        self.with_pictures = None               # the message whose pictures the user wants to see: (folder, number)
        self.getting = None                     # what mailget.py does: (its number or None, files that maild makes, since when)
        self.offers = None                      # what the button for them says
        w.add("text", "status", x=8, y=-21, width=-8, height=16, color="grey")
        w.set(focus="messages")
        self.text, self.pointer = Body(self.page), Pointer()
        self.folders, self.folder = [], "INBOX"
        self.numbers, self.infos, self.known = [], {}, {}
        self.chosen = self.shown = None
        self.files = []
        self.pid = self.pipe = None
        self.said, self.last = "", None
        self.drawn = {}
        self.saves, self.saved_in = {}, "/home/downloads"       # attachments that maild is getting: PART NUMBER FOLDER: where they go
        self.taking = None                      # a message that is forwarded or written on, whose files maild is getting: (which of both, info, folder, number)

    # ---- maild ----
    def connect(self, account):
        self.disconnect()
        for name in "status", "server", "said", "do":
            if os.path.exists(f"{STATE}/{name}"):
                os.remove(f"{STATE}/{name}")
        shutil.rmtree(STATE + "/saved", ignore_errors=True)
        self.saves = {}
        _, pids, self.pipe = planpi.shell("/bin/maild.py", "/", STATE + "/output", True)
        if not pids:
            raise OSError("/bin/maild.py can't be started")
        self.pid = pids[0]
        planpi.feed(self.pipe, "".join(account.get(k, "") + "\n" for k in ("imap", "smtp", "user", "password", "name", "zone")))

    def disconnect(self):
        if self.pid:
            planpi.feed(self.pipe, None)
            if planpi.running(self.pid):
                planpi.kill(self.pid)
            self.pid = None

    # ---- what there is ----
    def put(self, part, text, **more):
        if self.drawn.get(part) != (text, more):
            self.drawn[part] = text, more
            self.w[part].set(**more)
            self.w[part].text = text

    # ---- those that are pages ----
    def stop_page(self):
        if self.making and planpi.running(self.making[0]):
            planpi.kill(self.making[0])
        self.making = None

    def room(self):
        width, height = self.w.size()
        return max(width - SIDE - 2 - 7, 100), max(height - BAR - LIST - 60 - 26, 50)

    def make_page(self, path):
        """Lets mailpage.py begin."""
        self.stop_page()
        size = self.room()
        out = STATE + "/page"
        if os.path.exists(out):
            os.remove(out)
        fresh(PAINTED)
        show = self.with_pictures and not self.getting
        _, pids, pipe = planpi.shell("/bin/mailpage.py", "/", out, True)
        if pids:
            planpi.feed(pipe, f"{path}\n{size[0]}\n{size[1]}\n{'show' if show else ''}\n")
            planpi.feed(pipe, None)
            self.making = pids[0], self.shown, size, time.ticks_ms()

    def look_page(self):
        """Puts it into the window when it is there. If it can't be made, the text stays."""
        pid, what, size, since = self.making
        out = STATE + "/page"
        ended = not planpi.running(pid)         # before reading: then nothing can come after that
        text = file_text(out, MOST_DRAWN) or ""
        if not text.endswith("\nend\n"):
            if ended or len(text) >= MOST_DRAWN or time.ticks_diff(time.ticks_ms(), since) > PATIENCE * (3 if self.with_pictures else 1):
                self.stop_page()
                self.wrong = what
                self.said, self.last = "This page can't be shown: here is its text.", time.ticks_ms()
            return
        self.stop_page()
        os.remove(out)
        if size != self.room():                 # the window has another size by now
            return self.make_page(f"{BOXES}/{self.folder}/{self.chosen}/page")
        head, _, body = text[:-4].partition("\n\n")
        long, back = re.search(r"^long: (\d{1,7})$", head, re.M), re.search(r"^background: (#[0-9a-f]{6})$", head, re.M)
        if not long or not back:
            self.wrong = what
            return
        count = re.search(r"^pictures: (\d{1,4})$", head, re.M)
        self.hidden = int(count.group(1)) if count else 0
        if count:
            self.wants = re.findall(r"^want: ([Hh][Tt][Tt][Pp][Ss]?://[!-~\u00a1-\uffff]+)$", head, re.M)[:100]
        lines, names = [], {}
        for line in body.split("\n"):
            m = PAINTING.match(line) if line.startswith("picture ") and self.with_pictures else None
            if m and m.group(1) not in names:
                names[m.group(1)] = right_size(f"{PAINTED}/{m.group(1)}", int(m.group(2)), int(m.group(3)))
            if line.startswith(DRAWN) or m and names[m.group(1)]:
                lines.append(line)
        self.drawing = "\n".join(lines)
        self.serial += 1
        look = {"scrolls": "yes", "long": long.group(1), "top": f"0 {self.serial}", "background": back.group(1), "copy": "yes"}
        try:
            part = self.w["page"]
        except KeyError:
            self.w["text"].remove()
            part = self.w.add("drawing", "page", x=SIDE + 2, y=BAR + LIST + 60, width=0, height=-26, **look)
        for name in names:
            if names[name]:
                os.rename(f"{PAINTED}/{name}", f"{part.folder}/{name}")
        part.set(**look)
        part.text = self.drawing
        for name in os.listdir(part.folder):
            if name.endswith(".ppm") and name not in names:
                os.remove(f"{part.folder}/{name}")

    # ---- their pictures ----
    def inside(self):
        """The files that maild makes of the pictures inside of the message."""
        return [f"{BOXES}/{self.folder}/{self.chosen}/inside-{i}" for i in range(1, 51) if f"inside {i}" in self.infos[self.chosen]]

    def get_pictures(self):
        """The user wants to see them."""
        self.stop_pictures()
        self.with_pictures = self.folder, self.chosen
        fresh(PICTURES)
        pid, files = None, self.inside()
        if self.wants:                          # mailpage.py can read all mail: were it deceived, an address of its own could tell some of it
            page = unescape(file_text(f"{BOXES}/{self.folder}/{self.chosen}/page") or "")
            self.wants = [url for url in self.wants if url in page or url[:6] == "https:" and url[6:] in page]
        if files:
            order(f"pictures {self.chosen} {self.folder}")
        if self.wants:
            planpi.replace(PICTURES + "/list", None, "".join(f"{i} {url}\n" for i, url in enumerate(self.wants)))
            _, pids = planpi.shell("/bin/mailget.py", "/", STATE + "/getting")
            pid = pids[0] if pids else None
            hosts = list(dict.fromkeys(re.match(r"\w+://([^/?#]*)", url).group(1) for url in self.wants))
            self.said, self.last = "Asking " + ", ".join(hosts[:4]) + (f" and {len(hosts) - 4} more" if len(hosts) > 4 else "") + " for pictures", time.ticks_ms()
        self.getting = pid, files, time.ticks_ms()

    def look_pictures(self, path):
        """When they are there, the page is made anew."""
        pid, files, since = self.getting
        late = time.ticks_diff(time.ticks_ms(), since) > 60000
        if not late and (pid and planpi.running(pid) or not all(os.path.exists(f) for f in files)):
            return
        self.stop_pictures()
        if self.wants:
            there = len(os.listdir(PICTURES)) - 1
            self.said, self.last = f"{there} of {len(self.wants)} pictures came", time.ticks_ms()
        self.make_page(path)

    def stop_pictures(self):
        if self.getting and self.getting[0] and planpi.running(self.getting[0]):
            planpi.kill(self.getting[0])
        self.getting = None

    def offer(self, text):
        """The button for them; None: there is nothing to show."""
        if text != self.offers:
            if self.offers:
                self.w["pictures"].remove()
            if text:
                self.w.add("button", "pictures", text, x=-272, y=BAR + LIST + 32, width=128, height=26)
            self.offers = text

    def end_page(self):
        """The text comes back."""
        self.stop_page()
        if self.drawing is not None:
            self.drawing = None
            self.w["page"].remove()
            self.page = self.w.add("page", "text", x=SIDE + 2, y=BAR + LIST + 60, width=0, height=-26, background="white", menu="Copy|Select all")

    def click_page(self, x, y):
        """Nothing opens before the user has seen where it leads."""
        found = link_at(self.drawing, x, y)
        if not found:
            return
        to, said = found
        if to[:7].lower() == "mailto:":
            return planpi.spawn("/apps/mail.py", to)
        try:
            host = (urlsplit(to).hostname or "").lower()
        except ValueError:
            host = ""
        if not re.match(r"(?i)https?://", to) or not host:
            self.said, self.last = "This link leads nowhere outside of the message.", time.ticks_ms()
            return
        other = pretends(said, host)
        shown = to if len(to) <= 300 else to[:300] + "..."
        text = (f"CAREFUL: it says {other[:60]}, but it leads to\n\n" if other else "This link leads to\n\n") + f"    {host[-70:]}\n\n" + "\n".join(shown[i:i + 70] for i in range(0, len(shown), 70))
        if dialog("Mail", text + "\n\nWhoever sent this message may see that you have opened it.", ("Open", "Cancel")) == "Open":
            planpi.spawn("/apps/browser.py", to)

    def read(self):
        self.folders = [line.split("\t") for line in (file_text(STATE + "/folders") or "").split("\n") if "\t" in line]
        path, now = f"{BOXES}/{self.folder}", {}
        try:
            numbers = [int(n) for n in os.listdir(path) if n.isdigit()]
        except OSError:
            numbers = []
        for n in numbers:
            seen = planpi.changes(f"{path}/{n}/info")
            if seen:
                old = self.known.get(n)
                now[n] = old if old and old[0] == seen else (seen, load(f"{path}/{n}/info"))
        self.known = now
        self.infos = {n: info for n, (_, info) in now.items()}
        self.numbers = sorted(self.infos, key=lambda n: (self.infos[n].get("date", ""), n), reverse=True)
        if self.chosen not in self.infos:
            self.chosen = None

    def draw(self):
        names = [f[0] for f in self.folders]
        self.put("folders", "\n".join(TITLES.get(n, n) for n in names), selected=names.index(self.folder) if self.folder in names else None)
        role = dict(self.folders).get(self.folder, "")
        lines = []
        for n in self.numbers:
            m = self.infos[n]
            who = m.get("from", "")
            if role in ("sent", "drafts"):
                who = "to " + ", ".join(mailtext.sender(a)[0] for a in mailtext.split(m.get("to", "")))
            mark = "* " if m.get("seen") == "no" else "> " if m.get("answered") == "yes" else "  "
            lines.append("\t".join(((mark + who)[:80], m.get("subject") or "(no subject)", m.get("date", ""))))
        self.put("messages", "\n".join(lines), selected=self.numbers.index(self.chosen) if self.chosen else None)
        new = sum(m.get("seen") == "no" for m in self.infos.values()) if self.folder == "INBOX" else 0
        self.title = f"Mail ({new})" if new else "Mail" if self.folder == "INBOX" else "Mail: " + self.folder
        if self.drawn.get("title") != self.title:
            self.drawn["title"] = self.title
            self.w.set(title=self.title)
        self.put("reply", "Edit" if role == "drafts" else "Reply")
        self.show()

    def show(self):
        """The message that is chosen."""
        m = self.infos.get(self.chosen)
        text = file_text(f"{BOXES}/{self.folder}/{self.chosen}/body") if m else ""
        now = self.folder, self.chosen, text is not None, self.as_text
        page = f"{BOXES}/{self.folder}/{self.chosen}/page"
        if m:
            head = mailtext.written(m.get("from", ""), m.get("address", "")), "to " + (m.get("to") or "?") + (", cc " + m["cc"] if m.get("cc") else ""), m.get("subject", "")
        else:
            head = ()
        room = max(20, (self.w.size()[0] - SIDE - (296 if self.offers else 160)) // 8)
        self.put("head", "\n".join(h if len(h) <= room else h[:room - 1] + "\u2026" for h in head))
        files = [m[f"file {i}"].split(" ", 3)[3] for i in range(1, 51) if len(m.get(f"file {i}", "").split(" ", 3)) == 4] if m else []
        if files != self.files:
            if self.files:
                self.w["files"].remove()
            if files:
                self.w.add("button", "files", f"Save... ({len(files)})", x=-136, y=BAR + LIST + 4, width=128, height=26, drop="|".join(f.replace("|", "-") for f in files))
            self.files = files
        views = bool(m and "page" in m)
        if views != self.views:
            self.views = views
            if views:
                self.w.add("button", "view", "As a page" if self.as_text else "As text", x=-136, y=BAR + LIST + 32, width=128, height=26)
            else:
                self.w["view"].remove()
        if now != self.shown:
            self.shown = now
            self.end_page()
            self.hidden, self.wants = 0, []
            if self.with_pictures != now[:2]:
                self.stop_pictures()
                self.with_pictures = None
            self.wrong = None
            self.text = Body(self.page, text if text is not None else "...")
            self.size()
        if views and not self.as_text and self.drawing is None and not self.making and self.wrong != now and os.path.exists(page):
            if os.stat(page).st_size:
                self.make_page(page)
            else:
                self.wrong = now
        if self.making:
            self.look_page()
        elif self.getting and self.drawing is not None:
            self.look_pictures(page)
        self.offer(None if self.drawing is None else "Getting them..." if self.getting else "Show pictures" if self.hidden and not self.with_pictures else None)
        if self.drawing is None:
            self.text.draw()

    def size(self):
        if self.drawing is not None:
            return self.make_page(f"{BOXES}/{self.folder}/{self.chosen}/page")      # for the new width; until then the old one stays
        width, height = self.w.size()
        self.text.resize(width - SIDE - 2, height - BAR - LIST - 60 - 26)

    def tell(self):
        for line in (planpi.take(STATE + "/said") or "").split("\n") if planpi.changes(STATE + "/said") else ():
            if line:
                good, _, self.said = line.partition(" ")
                self.last = time.ticks_ms()
                if good == "wrong" and not self.said.startswith("Not sent"):    # that, its own window says
                    self.taking = None
                    dialog("Mail", wrapped(self.said))
        status = load(STATE + "/status")
        if self.last and time.ticks_diff(time.ticks_ms(), self.last) < 15000:
            text = self.said
        elif not self.pid:
            text = "Not connected. Setup connects your mail."
        elif not planpi.running(self.pid) and status.get("state") != "refused":
            text = "The connection has ended. Setup starts it again."
        else:
            text = status.get("text", "Connecting...")
        self.put("status", text[:max(20, self.w.size()[0] // 8 - 2)])

    # ---- what the user does ----
    def choose(self, n):
        if 0 <= n < len(self.numbers):
            self.chosen = self.numbers[n]
            if self.infos[self.chosen].get("seen") == "no" or not os.path.exists(f"{BOXES}/{self.folder}/{self.chosen}/body") or "page" in self.infos[self.chosen] and not os.path.exists(f"{BOXES}/{self.folder}/{self.chosen}/page"):
                order(f"open {self.chosen} {self.folder}")

    def write(self, all=False):
        self.open_draft(*answer(self.infos[self.chosen], file_text(f"{BOXES}/{self.folder}/{self.chosen}/body") or "", load(ACCOUNT).get("user", ""), self.chosen, self.folder, all))

    def take(self, how):
        """Forwards a message, or goes on writing a draft. Its text and files must all be here first."""
        info, folder, number = self.infos[self.chosen], self.folder, self.chosen
        words = info.get("text", "").split(" ")
        if how == "again" and len(words) > 2 and int(words[2]) > 1 << 18:
            return dialog("Mail", "This draft is too long to be changed here:\nits end would be lost.")
        files = [info[f"file {i}"].split(" ", 3) for i in range(1, 51) if f"file {i}" in info]
        path = f"{BOXES}/{folder}/{number}"
        shutil.rmtree(path + "/files", ignore_errors=True)
        if files or not os.path.exists(path + "/body"):
            if self.taking:
                return dialog("Mail", "One moment: the attachments of another message are still coming.")
            if not self.pid or not planpi.running(self.pid):
                return dialog("Mail", "Mail isn't connected, and not all of this message is here.")
            if sum(int(f[2]) * 3 // 4 if f[1] == "base64" else int(f[2]) for f in files if f[2].isdigit()) > MOST_FILES:
                if how == "again":
                    return dialog("Mail", f"The attachments of this draft have more than {MOST_FILES >> 20} MB:\nthat is too much to change it here.")
                if not os.path.exists(path + "/body") or dialog("Mail", f"The attachments are too large to be sent on:\nmore than {MOST_FILES >> 20} MB. Forward only the text?", ("Only the text", "Cancel")) != "Only the text":
                    return
            else:
                self.taking = how, info, folder, number
                self.said, self.last = "Getting all of the message...", time.ticks_ms()
                return order(f"files {number} {folder}")
        self.taken(how, info, folder, number)

    def save(self, n):
        """Asks where an attachment goes. maild gets it, and look_saves puts it there."""
        part, number, folder = n + 1, self.chosen, self.folder
        name = self.infos[number].get(f"file {part}", "").split(" ", 3)
        if len(name) < 4:
            return
        if not self.pid or not planpi.running(self.pid):
            return dialog("Mail", "Mail isn't connected: the attachment is on the server.")
        path = choose("Save attachment", "Save", self.saved_in, save=free_name(self.saved_in, name[3].replace("/", "-")))
        if path:
            self.saved_in = os.path.dirname(path)
            self.saves[f"{part} {number} {folder}"] = path
            self.said, self.last = f"Getting {os.path.basename(path)}...", time.ticks_ms()
            order(f"save {part} {number} {folder}")

    def look_saves(self):
        for key, path in list(self.saves.items()):
            file = f"{STATE}/saved/{key}"
            if not os.path.exists(file):
                continue
            del self.saves[key]
            try:
                move(file, path)
                self.said, self.last = f"Saved: {path}", time.ticks_ms()
            except OSError as e:
                os.remove(file)
                dialog("Mail", explain(path, e))

    def look_taken(self):
        """Whether what take() waits for is there."""
        how, info, folder, number = self.taking
        if os.path.isdir(f"{BOXES}/{folder}/{number}/files"):
            self.taking = None
            self.taken(how, info, folder, number)
        elif not self.pid or not planpi.running(self.pid) or not os.path.isdir(f"{BOXES}/{folder}/{number}"):
            self.taking = None
            dialog("Mail", "The attachments didn't come: try it again.")

    def taken(self, how, info, folder, number):
        path = f"{BOXES}/{folder}/{number}"
        text = file_text(path + "/body")
        if text is None:
            return dialog("Mail", "The text of this message can't be read.")
        values, text = passed_on(info, text) if how == "forward" else again(info, text, number, folder)
        if os.path.isdir(path + "/files"):
            if os.listdir(path + "/files"):
                values["files"] = f"{ATTACHED}/{time.time_ns()}"
                os.rename(path + "/files", values["files"])     # the message itself may go meanwhile
            else:
                os.rmdir(path + "/files")
        self.open_draft(values, text)

    def open_draft(self, values, text):
        draft = f"{STATE}/reply-{time.time_ns()}"
        planpi.replace(draft, None, "".join(f"{k}: {v}\n" for k, v in values.items()) + "\n" + text)
        planpi.spawn("/apps/mail.py", "--draft", draft)

    def event(self, e):
        if e.kind == "select" and e.name == "folders" and 0 <= e.values[0] < len(self.folders):
            self.folder, self.chosen, self.known = self.folders[e.values[0]][0], None, {}
            order("look " + self.folder)
        elif e.kind == "select" and e.name == "messages":
            self.choose(e.values[0])
        elif e.kind == "open" and e.name == "messages":
            if dict(self.folders).get(self.folder) == "drafts" and 0 <= e.values[0] < len(self.numbers):
                self.choose(e.values[0])
                self.take("again")
        elif e.kind == "click" and e.name == "setup":
            self.setup()
        elif e.kind == "click" and e.name == "view" and self.views:
            self.as_text = not self.as_text
            planpi.replace(SHOW, None, f"show: {'text' if self.as_text else 'page'}\n")
            self.w["view"].text = "As a page" if self.as_text else "As text"
        elif e.kind == "click" and e.name == "pictures":
            if self.drawing is not None and self.hidden and not self.getting:
                self.get_pictures()
        elif e.kind == "press" and e.name == "page":
            if self.drawing is not None:
                self.click_page(*e.values)
        elif self.drawing is not None and e.kind in ("press", "drag", "wheel", "key") and not (e.kind == "key" and e.values[0] == planpi.DELETE):
            pass                                # the text isn't there now
        elif e.kind == "click" and e.name == "new":
            planpi.spawn("/apps/mail.py", "--draft", "")
        elif e.kind == "resize":
            self.size()
        elif e.kind == "menu" and e.name == "files" and self.chosen:
            self.save(e.values[0])
        elif e.kind == "click" and e.name in ("reply", "all", "forward", "delete", "unread") or e.kind == "key" and e.values[0] == planpi.DELETE:
            if not self.chosen:
                return dialog("Mail", "Select a message first.")
            if e.name == "forward":
                return self.take("forward")
            if e.name in ("reply", "all") and dict(self.folders).get(self.folder) == "drafts":
                return self.take("again")
            if e.name in ("reply", "all"):
                return self.write(e.name == "all")
            if e.name == "unread":
                order(f"unread {self.chosen} {self.folder}")
                self.chosen = None
                return
            if dict(self.folders).get(self.folder) == "trash" and dialog("Mail", "Delete it for good?", ("Delete", "Cancel")) != "Delete":
                return
            order(f"delete {self.chosen} {self.folder}")
            at = self.numbers.index(self.chosen)
            self.numbers.remove(self.chosen)
            self.choose(min(at, len(self.numbers) - 1))     # the next one
        elif e.kind == "key":                   # only what changes nothing
            k = e.values[0]
            if k in (ctrl("A"), ctrl("C")) or k >= planpi.SPECIAL and k & 0xFFFF != planpi.DELETE & 0xFFFF:
                self.text.handle(k)
                self.text.show_cursor()
        else:
            mouse(self.text, self.pointer, e, ("C", "A"))

    def setup(self, password=False):
        """Asks for the account, and closes when the server has taken it."""
        old = load(ACCOUNT)
        faces = {} if old else load("/home/faces/account")          # the same mail, most likely
        known = old or {"user": faces.get("user", ""), "imap": faces.get("server", ""), "own": faces.get("own", ""), "password": faces.get("password", "")}
        w = Window("Mail: your account", width=540, height=414, resizable="no", place="center")
        try:
            keep = "password" in old
            own = known.get("own") == "yes"
            for name, title, y, value in (("name", "Your name", 16, old.get("name", "")), ("address", "Mail address", 50, known.get("user", "")), ("password", "Password", 84, ""),
                                          ("imap", "Server", 118, known.get("imap", "") if own else ""), ("smtp", "To send with", 152, old.get("smtp", "") if old.get("own smtp") == "yes" else "")):
                w.add("text", "t " + name, title, x=16, y=y + 5, color="blue")
                w.add("field", name, value, x=130, y=y, width=-16, height=26, secret="yes" if name == "password" else None)
            w.add("text", "advice", advice(known.get("user", "")), x=130, y=186, width=-16, height=48, color="grey")
            w.add("text", "result", "The password of faces is used if you give none." if faces.get("password") else "", x=16, y=246, width=-16, height=64, color="red")
            w.add("text", "notice", notice.MAIL, x=16, y=-88, width=-16, height=32, color="red")
            w.add("button", "keep", "Password: " + ("keep it" if keep else "ask each time"), x=16, y=-40, width=200, height=28)
            w.add("button", "ok", "Connect", x=-112, y=-40, width=96, height=28)
            w.set(focus="password" if password else "address" if known.get("user") == "" else "password")
            trying = None
            for e in w.events(every=0.3):
                if e.kind == "change" and e.name == "address":
                    if w["advice"].text != advice(w["address"].text):
                        w["advice"].text = advice(w["address"].text)
                elif e.kind == "click" and e.name == "keep":
                    if keep or dialog("Mail", "The password will be in the file /home/mail/account, as it is. Whoever can read\nthis disk can read it. The browser can't. Keep it there?", ("Keep it", "Cancel")) == "Keep it":
                        keep = not keep
                        w["keep"].text = "Password: " + ("keep it" if keep else "ask each time")
                elif e.kind == "enter" or e.kind == "click" and e.name == "ok":
                    address, imap, smtp = (w[n].text.strip() for n in ("address", "imap", "smtp"))
                    secret = w["password"].text or (known.get("password", "") if address == known.get("user") else "")
                    if not mailtext.ADDRESS.match(address):
                        w["result"].text = "A mail address looks like ann@example.com."
                    elif not secret:
                        w["result"].text = "The password is missing."
                    elif not re.match(r"[A-Za-z0-9.:\s-]*$", imap + smtp):
                        w["result"].text = "A server looks like imap.example.com, or imap.example.com:993."
                    else:
                        trying = {"imap": imap or servers(address), "own": "yes" if imap else "no", "smtp": smtp or senders(address, imap), "own smtp": "yes" if smtp else "no",
                                  "user": address, "password": secret, "name": mailtext.HIDDEN.sub(" ", w["name"].text).strip(), "zone": old.get("zone", "")}
                        w["result"].text = "Connecting..."
                        self.connect(trying)
                if trying:
                    status = load(STATE + "/status")
                    server = file_text(STATE + "/server")
                    if server:
                        trying["imap"] = server.strip()     # the one that was there
                        lines = [f"{k}: {v}\n" for k, v in trying.items() if v and (keep or k != "password")]
                        planpi.replace(ACCOUNT, None, "".join(lines))
                        return
                    alive = planpi.running(self.pid)
                    text = status.get("text", "") if alive or status.get("state") == "refused" else "The connection has ended."
                    if status.get("state") in ("refused", "waiting") or not alive:
                        self.disconnect()
                        trying = None
                    if text and w["result"].text != text:
                        w["result"].text = text.replace(" I'll try again.", "")
            if trying:
                self.disconnect()               # the window was closed meanwhile
        finally:
            w.close()
        if not self.pid and "password" in old:  # as it was before
            self.connect(old)

    def run(self):
        account = load(ACCOUNT)
        watches = [planpi.Watch(p) for p in (self.w.folder, STATE, BOXES)]
        try:
            if account.get("password"):
                self.connect(account)
            self.read()
            self.draw()
            self.tell()
            if not account.get("password"):
                self.setup(password=bool(account))
            while True:
                for watch in watches:
                    watch.look()
                if not planpi.changes(self.w.folder):
                    return
                for e in self.w.poll():
                    if e.kind == "close":
                        return self.w.close()
                    self.event(e)
                self.read()
                self.draw()
                if self.saves:
                    self.look_saves()
                self.tell()
                if self.taking:
                    self.look_taken()
                poll = select.poll()
                for watch in watches:
                    poll.register(watch, select.POLLIN)
                poll.poll(200 if self.making or self.getting or self.taking else 5000)
        finally:
            self.stop_pictures()
            self.stop_page()
            self.disconnect()


def main(args):
    for folder in BOXES, STATE, OUTBOX, PICTURES, PAINTED, ATTACHED, "/home/downloads":
        os.makedirs(folder, exist_ok=True)
    if args[:1] == ["--draft"]:
        values, text = {}, ""
        if len(args) > 1 and args[1]:
            head, _, text = (file_text(args[1]) or "").partition("\n\n")
            values = {k: v for k, colon, v in (line.partition(": ") for line in head.split("\n")) if colon}
            os.remove(args[1])
        Writing(values, text).run()
    elif args:
        address = args[0][7:].partition("?")[0] if args[0].lower().startswith("mailto:") else args[0]
        Writing({"to": address}).run()
    elif sum(t[1] == "maild.py" for t in planpi.tasks()):
        dialog("Mail", "Mail is open already.")
    else:
        if sum(t[1] == "mail.py" for t in planpi.tasks()) == 1:     # of messages that were being written when all ended
            fresh(ATTACHED)
        Mail().run()


if __name__ == "__main__":
    if "--help" in sys.argv:
        sys.exit(print(__doc__))
    try:
        main(sys.argv[1:])
    except FileNotFoundError as e:              # the window was removed
        if "/windows/" not in str(e):
            raise
