class URLError(OSError):
    def __init__(self, reason, filename=None):
        super().__init__(reason)
        self.reason = reason

    def __str__(self):
        return f"<urlopen error {self.reason}>"


class HTTPError(URLError):
    """Also the answer itself: it can be read."""

    def __init__(self, url, code, msg, hdrs, fp):
        super().__init__(msg)
        self.url, self.code, self.status, self.msg, self.headers, self.fp = url, code, code, msg, hdrs, fp

    def read(self, size=None):
        return self.fp.read(size)

    def close(self):
        self.fp.close()

    def geturl(self):
        return self.url

    def __str__(self):
        return f"HTTP Error {self.code}: {self.msg}"
