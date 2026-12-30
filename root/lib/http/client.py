"""The web's protocol, HTTP/1.1, as in CPython's http.client."""
import socket

HTTP_PORT, HTTPS_PORT = 80, 443
MAX_LINE, MAX_HEADERS = 65536, 200
responses = {200: "OK", 201: "Created", 204: "No Content", 301: "Moved Permanently", 302: "Found", 303: "See Other", 304: "Not Modified",
             307: "Temporary Redirect", 308: "Permanent Redirect", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
             405: "Method Not Allowed", 410: "Gone", 418: "I'm a Teapot", 429: "Too Many Requests", 500: "Internal Server Error", 501: "Not Implemented",
             502: "Bad Gateway", 503: "Service Unavailable", 504: "Gateway Timeout"}


class HTTPException(Exception):
    pass


class BadStatusLine(HTTPException):
    pass


class RemoteDisconnected(ConnectionResetError):
    pass


class IncompleteRead(HTTPException):
    def __init__(self, partial, expected=None):
        super().__init__(f"IncompleteRead({len(partial)} bytes read)")
        self.partial, self.expected = partial, expected


class InvalidURL(HTTPException):
    pass


class CannotSendRequest(HTTPException):
    pass


ResponseNotReady = CannotSendRequest


class HTTPMessage:
    """Headers. Their names mean the same in upper and lower case."""

    def __init__(self, items):
        self._items = items

    def get(self, name, default=None):
        values = self.get_all(name)
        return values[0] if values else default

    def get_all(self, name, default=None):
        name = name.lower()
        return [v for k, v in self._items if k.lower() == name] or default

    def __getitem__(self, name):
        return self.get(name)

    def __contains__(self, name):
        return self.get(name) is not None

    def items(self):
        return list(self._items)

    def keys(self):
        return [k for k, _ in self._items]

    __iter__ = lambda self: iter(self.keys())
    __len__ = lambda self: len(self._items)

    def get_content_type(self):
        return self.get("Content-Type", "text/plain").split(";")[0].strip().lower()

    def get_content_charset(self, default=None):
        for part in self.get("Content-Type", "").split(";")[1:]:
            name, _, value = part.strip().partition("=")
            if name.lower() == "charset":
                return value.strip("\"' ").lower()
        return default


class _Reader:
    """Reads from a connection in larger pieces."""

    def __init__(self, sock):
        self.sock, self.data = sock, b""

    def fill(self):
        more = self.sock.recv(16384)
        self.data = self.data + more if self.data else more
        return len(more)

    def line(self):
        start = 0
        while True:
            end = self.data.find(b"\n", start)
            if end >= 0:
                line, self.data = self.data[:end], self.data[end + 1:]
                return line[:-1] if line[-1:] == b"\r" else line
            start = len(self.data)
            if start > MAX_LINE:
                raise HTTPException("a line is too long")
            if not self.fill():
                line, self.data = self.data, b""
                return line or None

    def some(self, size):
        """Between 1 and size bytes; b"" at the end."""
        if not self.data:
            self.fill()
        out, self.data = self.data[:size], self.data[size:]
        return out


class HTTPResponse:
    def __init__(self, reader, method, connection=None):
        self._reader, self._connection = reader, connection
        while True:
            line = reader.line()
            if line is None:
                raise RemoteDisconnected("Remote end closed connection without response")
            words = line.decode("latin-1").split(None, 2)
            if len(words) < 2 or not words[0].startswith("HTTP/") or not words[1].isdigit():
                raise BadStatusLine(line[:100].decode("latin-1"))
            self.version = 10 if words[0] == "HTTP/1.0" else 11
            self.status = self.code = int(words[1])
            self.reason = words[2] if len(words) > 2 else ""
            items = []
            while True:
                line = reader.line()
                if not line:
                    break
                text = line.decode("latin-1")
                if text[0] in " \t" and items:              # goes on from the line before
                    items[-1] = items[-1][0], items[-1][1] + " " + text.strip()
                    continue
                name, colon, value = text.partition(":")
                if colon:
                    items.append((name.strip(), value.strip()))
                if len(items) > MAX_HEADERS:
                    raise HTTPException("got more than 200 headers")
            if self.status != 100:
                break
        self.headers = self.msg = HTTPMessage(items)
        self.chunked = "chunked" in self.headers.get("Transfer-Encoding", "").lower()
        length = self.headers.get("Content-Length", "")
        self.length = int(length) if length.isdigit() and not self.chunked else None      # what is left; None: unknown
        if method == "HEAD" or self.status in (204, 304) or self.status < 200:
            self.length, self.chunked = 0, False
        self._chunk = 0                                     # left of this chunk; -1: no more
        keep = self.headers.get("Connection", "").lower()
        self.will_close = "close" in keep or self.version == 10 and "keep-alive" not in keep or self.length is None and not self.chunked
        self.closed = False
        if self.length == 0:
            self._finish()

    def getheader(self, name, default=None):
        values = self.headers.get_all(name)
        return ", ".join(values) if values else default

    def getheaders(self):
        return self.headers.items()

    def _finish(self):
        self.closed = True
        if self._connection:
            self._connection._done(self)
            self._connection = None

    isclosed = lambda self: self.closed

    def read1(self, size=16384):
        """What has arrived, up to size bytes; waits for at least one. b"": the end."""
        if self.closed:
            return b""
        if self.chunked:
            if self._chunk == 0:
                line = self._reader.line()
                try:
                    self._chunk = int((line or b"").split(b";")[0].strip(), 16)
                except ValueError:
                    raise IncompleteRead(b"")
                if self._chunk < 0:
                    raise IncompleteRead(b"")
                if self._chunk == 0:
                    while self._reader.line():              # trailers
                        pass
                    self._finish()
                    return b""
            data = self._reader.some(min(size, self._chunk))
            if not data:
                raise IncompleteRead(b"", self._chunk)
            self._chunk -= len(data)
            if self._chunk == 0:
                self._reader.line()
            return data
        data = self._reader.some(size if self.length is None else min(size, self.length))
        if self.length is not None:
            if not data:
                raise IncompleteRead(b"", self.length)
            self.length -= len(data)
        if not data or self.length == 0:
            self._finish()
        return data

    def readinto1(self, buffer):
        """Like read1(), into a buffer: leaves nothing behind to clean up. Not when it is chunked."""
        reader = self._reader
        if self.closed or reader.data or self.chunked or self.length is None:
            data = self.read1(len(buffer))
            buffer[:len(data)] = data
            return len(data)
        n = reader.sock.recv_into(buffer, min(len(buffer), self.length))
        if not n:
            raise IncompleteRead(b"", self.length)
        self.length -= n
        if not self.length:
            self._finish()
        return n

    def read(self, size=None):
        parts, left = [], -1 if size is None or size < 0 else size
        while left:
            data = self.read1(16384 if left < 0 else min(left, 16384))
            if not data:
                break
            parts.append(data)
            if left > 0:
                left -= len(data)
        return b"".join(parts)

    def close(self):
        if not self.closed:
            self.will_close = True
            self._finish()

    def geturl(self):
        return self.url

    def info(self):
        return self.headers

    def getcode(self):
        return self.status

    def __iter__(self):
        rest = b""
        while True:
            data = self.read1()
            if not data:
                break
            lines = (rest + data).split(b"\n")
            rest = lines.pop()
            for line in lines:
                yield line + b"\n"
        if rest:
            yield rest

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class HTTPConnection:
    default_port = HTTP_PORT

    def __init__(self, host, port=None, timeout=30, source_address=None):
        if port is None and ":" in host:
            host, _, port = host.rpartition(":")
            if port and not port.isdigit():
                raise InvalidURL("nonnumeric port: '%s'" % port)
        self.host, self.port, self.timeout = host, int(port or self.default_port), timeout
        self.sock = self._reader = self._waiting = None

    def set_debuglevel(self, level):
        pass

    def connect(self):
        self.sock = socket.create_connection((self.host, self.port), self.timeout)

    def close(self):
        if self.sock:
            self.sock.close()
        self.sock = self._reader = self._waiting = None

    def _done(self, response):
        self._waiting = None
        if response.will_close:
            self.close()

    def request(self, method, url, body=None, headers={}, encode_chunked=False):
        if self._waiting:
            raise CannotSendRequest("the last answer hasn't been read")
        if isinstance(body, str):
            body = body.encode()
        names = [k.lower() for k in headers]
        lines = [f"{method} {url or '/'} HTTP/1.1"]
        if "host" not in names:
            lines.append(f"Host: {self.host}" + (f":{self.port}" if self.port != self.default_port else ""))
        if "accept-encoding" not in names:
            lines.append("Accept-Encoding: identity")
        if body is not None and "content-length" not in names or method in ("POST", "PUT", "PATCH") and body is None:
            lines.append(f"Content-Length: {len(body or b'')}")
        lines += [f"{k}: {v}" for k, v in headers.items()]
        for i, line in enumerate(lines):
            if "\r" in line or "\n" in line or not i and line.count(" ") != 2:
                raise InvalidURL("URL or header can't contain control characters or spaces")
        if not self.sock:
            self.connect()
        if not self._reader:
            self._reader = _Reader(self.sock)
        data = "\r\n".join(lines).encode("latin-1") + b"\r\n\r\n" + (body or b"")
        view = memoryview(data)
        at = 0
        while at < len(data):
            at += self.sock.send(view[at:at + 4096])
        self._waiting = method

    def getresponse(self):
        if not self._waiting:
            raise ResponseNotReady("nothing has been asked")
        try:
            return HTTPResponse(self._reader, self._waiting, self)
        except BaseException:
            self.close()
            raise


class HTTPSConnection(HTTPConnection):
    default_port = HTTPS_PORT

    def __init__(self, host, port=None, timeout=30, source_address=None, context=None):
        super().__init__(host, port, timeout, source_address)
        self._context = context

    def connect(self):
        import ssl
        super().connect()
        plain = self.sock
        try:
            self.sock = (self._context or ssl.create_default_context()).wrap_socket(plain, server_hostname=self.host)
        except BaseException:
            plain.close()
            self.sock = None
            raise
