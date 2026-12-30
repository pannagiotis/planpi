"""Gets pages and pictures. While it waits it calls check(), which may raise Stopped."""
import http.client
import io
import select
import time

import ssl
from urllib.parse import urljoin, urlsplit, quote

MAX_PAGE = 3 << 20
MAX_REDIRECTS = 10
MAX_OPEN = 10


class Stopped(Exception):
    pass


class Problem(Exception):
    """Something to tell the user."""


class Private(Problem):
    """The limits don't allow this address."""


class Patient:
    """A connection that looks up now and then while it waits."""

    def __init__(self, plain, sock, check, seconds):
        self.sock, self.check, self.seconds = sock, check, seconds
        plain.settimeout(0.2)

    def recv(self, size):
        return self.receive(self.sock.recv, size)

    def recv_into(self, buffer, size):
        return self.receive(self.sock.recv_into, buffer, size)

    def receive(self, how, *values):
        waited = 0
        while True:
            try:
                data = how(*values)
                self.check()
                return data
            except TimeoutError:
                self.check()
                waited += 1
                if waited > self.seconds * 5:
                    raise TimeoutError(110, "the server doesn't answer any more")

    def send(self, data):
        waited = 0
        while True:
            try:
                return self.sock.send(data)
            except TimeoutError:
                self.check()
                waited += 1
                if waited > self.seconds * 5:
                    raise

    def close(self):
        self.sock.close()


class Answer:
    def __init__(self, url, status, headers, data, cut):
        self.url, self.status, self.headers, self.data, self.cut = url, status, headers, data, cut
        self.kind = headers.get_content_type() if headers.get("Content-Type") else guess(data)
        self.charset = headers.get_content_charset()


def guess(data):
    start = data[:512].lstrip().lower()
    if start.startswith(b"<!doctype html") or b"<html" in start or b"<head" in start:
        return "text/html"
    return "application/octet-stream" if b"\0" in data[:512] else "text/plain"


def clean(url):
    """An address as it is sent: without spaces and with only ASCII."""
    parts = urlsplit(url)
    host = parts.netloc
    if any(ord(c) >= 128 for c in host):
        host = ".".join(label if all(ord(c) < 128 for c in label) else "xn--" + punycode(label.lower()) for label in host.split("."))
    path = quote(parts.path or "/", "/%:@!$&'()*+,;=~|[]")
    query = quote(parts.query, "/%:@!$&'()*+,;=?~|[]{}")
    return parts.scheme + "://" + host + path + ("?" + query if query else "") + ("#" + parts.fragment if parts.fragment else "")


def punycode(label):
    """RFC 3492: names of hosts in other alphabets."""
    out = [c for c in label if ord(c) < 128]
    done = basic = len(out)
    if basic:
        out.append("-")
    n, delta, bias = 128, 0, 72
    while done < len(label):
        m = min(ord(c) for c in label if ord(c) >= n)
        delta += (m - n) * (done + 1)
        n = m
        for c in label:
            if ord(c) < n:
                delta += 1
            elif ord(c) == n:
                q, k = delta, 36
                while True:
                    t = 1 if k <= bias else 26 if k >= bias + 26 else k - bias
                    if q < t:
                        break
                    out.append("abcdefghijklmnopqrstuvwxyz0123456789"[t + (q - t) % (36 - t)])
                    q = (q - t) // (36 - t)
                    k += 36
                out.append("abcdefghijklmnopqrstuvwxyz0123456789"[q])
                delta = delta // 700 if done == basic else delta // 2
                delta += delta // (done + 1)
                k = 0
                while delta > 455:
                    delta //= 35
                    k += 36
                bias = k + 36 * delta // (delta + 38)
                delta = 0
                done += 1
        delta += 1
        n += 1
    return "".join(out)


class Cookies:
    """What sites want to be told again next time. Only in memory: closing the browser forgets it."""

    def __init__(self):
        self.all = {}                               # (domain, path, name): (value, only this host, only encrypted, not for scripts, also in pages of others)

    def set(self, url, line, script=False, across=False):
        """script: it is one that wants this, and not the server. across: the page is shown inside of one from another site."""
        parts = urlsplit(url)
        host = parts.hostname
        first, *rest = line.split(";")
        name, equals, value = first.partition("=")
        name, value = name.strip(), value.strip()
        if not equals or not name or len(line) > 4096:
            return
        options = {}
        for option in rest:
            k, _, v = option.partition("=")
            options[k.strip().lower()] = v.strip()
        domain = options.get("domain", "").lstrip(".").lower()
        exact = not domain
        if domain and domain != host:
            labels = domain.split(".")              # not for all of .com or .co.uk
            if not host.endswith("." + domain) or len(labels) < 2 or len(labels) == 2 and len(labels[0]) <= 3 and len(labels[1]) == 2:
                return
        secure = "secure" in options
        if (secure or name.startswith("__")) and parts.scheme != "https":
            return
        path = options.get("path", "")
        if path[:1] != "/":
            path = parts.path.rpartition("/")[0] or "/"
        key, secret = (domain or host, path, name), "httponly" in options
        if script and (secret or key in self.all and self.all[key][3]):
            return
        everywhere = options.get("samesite", "").lower() == "none" and secure
        if across and not everywhere:
            return
        age = options.get("max-age", "")
        gone = age[:1] == "-" or age == "0" or "1970" in options.get("expires", "") and not age
        self.all.pop(key, None)
        if not gone:
            if len(self.all) >= 500:
                del self.all[next(iter(self.all))]
            self.all[key] = value, exact, secure, secret, everywhere

    def get(self, url, script=False, across=False):
        """across: for a page inside of one from another site. It gets only what the server gave out for that (SameSite=None), so
        that nobody can show you your own pages somewhere and have you press buttons there."""
        parts = urlsplit(url)
        host, path, out = parts.hostname, parts.path or "/", []
        for (domain, where, name), (value, exact, secure, secret, everywhere) in self.all.items():
            if not (script and secret) and (everywhere or not across) and (host == domain or not exact and host.endswith("." + domain)) and (not secure or parts.scheme == "https"):
                if path == where or path.startswith(where if where[-1] == "/" else where + "/"):
                    out.append((len(where), f"{name}={value}"))
        out.sort(key=lambda c: -c[0])
        return "; ".join(c for _, c in out)


class Fetcher:
    def __init__(self, check, agent):
        self.check, self.agent = check, agent
        self.cookies = Cookies()
        self.open = []                              # ((scheme, host, port), connection): those that can be used again
        self.context = ssl.create_default_context()
        self.context.set_alpn_protocols(["http/1.1"])

    def connect(self, scheme, host, port):
        plain = http.client.HTTPConnection(host, port, 12)
        try:
            plain.connect()
        except PermissionError:
            raise Private
        sock = plain.sock
        if scheme == "https":
            try:
                sock = self.context.wrap_socket(sock, server_hostname=host)
            except BaseException:
                plain.close()
                raise
        plain.default_port = 443 if scheme == "https" else 80
        plain.sock = Patient(plain.sock, sock, self.check, 30)
        return plain

    def take(self, key):
        """An open connection to there that isn't in use, or None."""
        for i, (where, connection) in enumerate(self.open):
            if where == key:
                del self.open[i]
                return connection

    def is_open(self, url):
        """Whether there is a connection to that server which isn't in use."""
        key = where(url)[0]
        return any(w == key for w, _ in self.open)

    def headers(self, accept):
        return {"User-Agent": self.agent, "Accept": accept, "Accept-Encoding": "gzip", "Accept-Language": "en,el;q=0.8", "Connection": "keep-alive"}

    def ask(self, url, accept, method="GET", body=None, more=()):
        """Asks for something and doesn't wait for it: several servers can be at work at once. get() takes what this returns."""
        check_address(url)
        key, path = where(clean(url))
        connection = self.take(key)
        old = connection is not None
        if not old:
            self.check()
            connection = self.connect(*key)
        try:
            headers = self.headers(accept)
            headers.update(more)
            connection.request(method, path, body, headers)
        except OSError:                             # it was closed meanwhile: get() asks again
            connection.close()
            return None
        except BaseException:
            connection.close()
            raise
        return connection, old

    def first(self, asked, wait):
        """Waits until one of these has an answer, and says which; None after so many ms."""
        if None in asked:
            return asked.index(None)
        for i, (connection, _) in enumerate(asked):
            if not connection.sock:
                return i
        poll = select.poll()
        socks = [connection.sock.sock for connection, _ in asked]
        for s in socks:
            poll.register(s, select.POLLIN)
        there = poll.poll(wait)
        self.check()
        return next(i for i, s in enumerate(socks) if s is there[0][0]) if there else None

    def once(self, url, method, body, headers, limit, progress, asked, page=True):
        key, path = where(url)
        connection, was_old = asked or (self.take(key), True)
        for attempt in range(2):
            old = connection is not None and was_old
            try:
                if not connection:
                    self.check()
                    connection = self.connect(*key)
                if not asked:
                    connection.request(method, path, body, headers)
                answer = connection.getresponse()
                break
            except (OSError, http.client.HTTPException) as e:
                if connection:
                    connection.close()
                connection = asked = None
                if not old or method != "GET" and body:     # an old one may have been closed meanwhile
                    raise
            except BaseException:
                if connection:
                    connection.close()
                raise
        parts, size, cut = [], 0, False
        try:
            if not page and answer.length:              # no pieces: collecting the garbage takes long when there is a large page
                if answer.length > limit:
                    connection.close()
                    return answer, b"", True
                data = bytearray(answer.length)
                view = memoryview(data)
                while size < len(data):
                    size += answer.readinto1(view[size:size + 16384])
                parts.append(data)
            while True:
                data = answer.read1(16384)
                if not data:
                    break
                parts.append(data)
                size += len(data)
                if progress:
                    progress(size, answer.length)
                if size > limit:
                    cut = True
                    break
        except (http.client.IncompleteRead, ConnectionResetError):
            if not size:
                raise
            cut = True
        except BaseException:
            connection.close()
            raise
        if cut:
            connection.close()
        elif connection.sock:
            if len(self.open) >= MAX_OPEN:
                self.open.pop(0)[1].close()
            self.open.append((key, connection))
        return answer, parts[0] if len(parts) == 1 else b"".join(parts), cut

    def get(self, url, method="GET", body=None, kind=None, limit=MAX_PAGE, progress=None, accept="text/html,*/*;q=0.5", page=True, asked=None, own=None, more=None, across=None, strict=False):
        """Follows redirections and returns an Answer. page: False for pictures, which get and set no cookies. asked: from ask().
        For what a script of a page wants: own is the origin of that, the only one that sets cookies, and more(url) gives headers.
        across(url): whether that is another site than the page which this one is shown in. strict: only encrypted."""
        for _ in range(MAX_REDIRECTS):
            parts = check_address(url)
            url = clean(url)
            headers = self.headers(accept)
            foreign = across is not None and across(url)
            cookies = self.cookies.get(url, across=foreign) if page else ""
            if cookies:
                headers["Cookie"] = cookies
            if body is not None and not own:
                headers["Content-Type"] = kind or "application/x-www-form-urlencoded"
            mine = False
            if strict and parts.scheme != "https":
                raise Problem("this isn't encrypted, and the page is")
            if own:
                mine = origin(url) == own
                headers.update(more(url))
            answer, data, cut = self.once(url, method, body, headers, limit, progress, asked, page)
            asked = None
            if page or mine:
                for line in answer.headers.get_all("Set-Cookie", []):
                    self.cookies.set(url, line, across=foreign)
            to = answer.getheader("Location")
            if answer.status in (301, 302, 303, 307, 308) and to:
                fragment = parts.fragment
                url = urljoin(url, to)
                if fragment and "#" not in url:
                    url += "#" + fragment
                if answer.status in (301, 302, 303):
                    method, body = "GET", None
                continue
            if "gzip" in answer.getheader("Content-Encoding", ""):
                data, more = unpack(data, limit * 2)
                cut = cut or more
            return Answer(url, answer.status, answer.headers, data, cut)
        raise Problem("This address leads in circles.")

    def close(self):
        while self.open:
            self.open.pop()[1].close()


def check_address(url):
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise Problem(f"This browser opens only http: and https: addresses, not {parts.scheme or 'this'}: ones.")
    if parts.username:
        raise Problem("Addresses with a name and a password in them are not opened: they are mostly used to deceive.")
    return parts


def origin(url):
    """What the rules for scripts are about: https://name, and the port if it is a special one."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{(parts.hostname or '').lower()}" + (f":{parts.port}" if parts.port and parts.port != (443 if parts.scheme == "https" else 80) else "")


def same_site(a, b):
    """Whether two addresses are of the same site: the same name, or one is a part of the other (www.example.org, example.org)."""
    a, b = ((urlsplit(url).hostname or "").lower() for url in (a, b))
    a, b = (name[4:] if name[:4] == "www." and "." in name[4:] else name for name in (a, b))
    if not a or not b or a == b:
        return a == b != ""
    long, short = (a, b) if len(a) > len(b) else (b, a)
    labels = short.split(".")
    common = len(labels) < 2 or len(labels) == 2 and len(labels[0]) <= 3 and len(labels[1]) == 2       # .com, .co.uk
    return long.endswith("." + short) and not common


def where(url):
    """The server, as (scheme, host, port), and what to ask it for."""
    parts = urlsplit(url)
    return (parts.scheme, parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)), (parts.path or "/") + ("?" + parts.query if parts.query else "")


def unpack(data, limit):
    """gzip; at most limit bytes, for a small file can become a huge one."""
    import deflate
    out, size = [], 0
    with deflate.DeflateIO(io.BytesIO(data), deflate.GZIP) as f:
        while size < limit:
            try:
                part = f.read(16384)
            except (OSError, EOFError):             # cut off
                return b"".join(out), True
            if not part:
                return b"".join(out), False
            out.append(part)
            size += len(part)
    return b"".join(out), True
