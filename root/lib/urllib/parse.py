"""Taking addresses of the web apart and putting them together."""
from collections import namedtuple

_safe = frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-~")
_schemes = ("http", "https", "ftp", "file", "ws", "wss", "")


class SplitResult(namedtuple("SplitResult", "scheme netloc path query fragment")):
    @property
    def hostname(self):
        host = self.netloc.rpartition("@")[2]
        host = host[1:].partition("]")[0] if host[:1] == "[" else host.partition(":")[0]
        return host.lower() or None

    @property
    def port(self):
        port = self.netloc.rpartition("@")[2].rpartition("]")[2].partition(":")[2]
        if not port:
            return None
        if not port.isdigit() or int(port) > 65535:
            raise ValueError("Port could not be cast to integer value")
        return int(port)

    @property
    def username(self):
        user, at, _ = self.netloc.rpartition("@")
        return user.partition(":")[0] if at else None

    @property
    def password(self):
        user, at, _ = self.netloc.rpartition("@")
        return user.partition(":")[2] or None if at else None

    def geturl(self):
        return urlunsplit(self)


class ParseResult(namedtuple("ParseResult", "scheme netloc path params query fragment")):
    hostname, port, username, password = SplitResult.hostname, SplitResult.port, SplitResult.username, SplitResult.password

    def geturl(self):
        return urlunparse(self)


def urlsplit(url, scheme="", allow_fragments=True):
    url = url.strip().replace("\n", "").replace("\r", "").replace("\t", "")
    netloc = query = fragment = ""
    i = url.find(":")
    if i > 0 and url[0].isalpha() and all(c.isalpha() or c.isdigit() or c in "+-." for c in url[:i]):
        scheme, url = url[:i].lower(), url[i + 1:]
    if allow_fragments:
        url, _, fragment = url.partition("#")
    url, _, query = url.partition("?")
    if url[:2] == "//":
        end = url.find("/", 2)
        end = len(url) if end < 0 else end
        netloc, url = url[2:end], url[end:]
    return SplitResult(scheme, netloc, url, query, fragment)


def urlunsplit(parts):
    scheme, netloc, path, query, fragment = parts
    if netloc or path[:2] == "//" or scheme in _schemes[:-1] and path[:1] in ("", "/"):
        path = "//" + netloc + ("/" if path and path[0] != "/" else "") + path
    return (scheme + ":" if scheme else "") + path + ("?" + query if query else "") + ("#" + fragment if fragment else "")


def urlparse(url, scheme="", allow_fragments=True):
    s, netloc, path, query, fragment = urlsplit(url, scheme, allow_fragments)
    head, slash, last = path.rpartition("/")
    last, _, params = last.partition(";")
    return ParseResult(s, netloc, head + slash + last, params, query, fragment)


def urlunparse(parts):
    scheme, netloc, path, params, query, fragment = parts
    return urlunsplit((scheme, netloc, path + (";" + params if params else ""), query, fragment))


def urljoin(base, url, allow_fragments=True):
    """The address that url means on the page base."""
    if not base or not url:
        return url or base
    b, u = urlsplit(base), urlsplit(url)
    if u.scheme and (u.scheme != b.scheme or u.scheme not in _schemes):
        return url
    if u.netloc:
        return urlunsplit((b.scheme,) + tuple(u)[1:])
    if not u.path:
        return urlunsplit((b.scheme, b.netloc, b.path, u.query or b.query, u.fragment))
    path = u.path if u.path[0] == "/" else (b.path.rpartition("/")[0] or "") + "/" + u.path
    out = []
    parts = path.split("/")
    for part in parts:
        if part == "..":
            if len(out) > 1:
                out.pop()
        elif part != ".":
            out.append(part)
    if parts[-1] in (".", ".."):
        out.append("")
    return urlunsplit((b.scheme, b.netloc, "/".join(out), u.query, u.fragment))


def urldefrag(url):
    head, _, fragment = url.partition("#")
    return head, fragment


def quote(text, safe="/", encoding="utf-8", errors="strict"):
    data = text.encode(encoding) if isinstance(text, str) else bytes(text)
    keep = _safe | set(safe.encode() if isinstance(safe, str) else safe)
    return "".join(chr(b) if b in keep else "%%%02X" % b for b in data)


def quote_plus(text, safe="", encoding="utf-8", errors="strict"):
    return quote(text, safe + " " if isinstance(safe, str) else safe + b" ", encoding).replace(" ", "+")


def unquote_to_bytes(text):
    data = text.encode() if isinstance(text, str) else text
    parts = data.split(b"%")
    out = [parts[0]]
    for part in parts[1:]:
        try:
            out.append(bytes([int(part[:2], 16)]) + part[2:] if len(part) >= 2 and part[:1] not in b"+- " else b"%" + part)
        except ValueError:
            out.append(b"%" + part)
    return b"".join(out)


def unquote(text, encoding="utf-8", errors="replace"):
    return unquote_to_bytes(text).decode(encoding, errors) if "%" in text else text


def unquote_plus(text, encoding="utf-8", errors="replace"):
    return unquote(text.replace("+", " "), encoding, errors)


def urlencode(query, doseq=False, safe="", encoding="utf-8", errors="strict", quote_via=quote_plus):
    out = []
    for k, v in query.items() if hasattr(query, "items") else query:
        for one in v if doseq and isinstance(v, (list, tuple)) else (v,):
            out.append("=".join(quote_via(x if isinstance(x, (str, bytes)) else str(x), safe) for x in (k, one)))
    return "&".join(out)


def parse_qsl(text, keep_blank_values=False, strict_parsing=False, encoding="utf-8", errors="replace"):
    out = []
    for pair in text.split("&"):
        k, _, v = pair.partition("=")
        if v or keep_blank_values and pair:
            out.append((unquote_plus(k), unquote_plus(v)))
    return out


def parse_qs(text, keep_blank_values=False, strict_parsing=False, encoding="utf-8", errors="replace"):
    out = {}
    for k, v in parse_qsl(text, keep_blank_values):
        out.setdefault(k, []).append(v)
    return out
