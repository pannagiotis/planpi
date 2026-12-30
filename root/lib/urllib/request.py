"""Getting things from the web: urlopen(url).read()"""
import http.client
from .error import HTTPError, URLError
from .parse import urljoin, urlsplit

AGENT = "Python-urllib/3.10"


class Request:
    def __init__(self, url, data=None, headers={}, origin_req_host=None, unverifiable=False, method=None):
        self.full_url, self.data, self.method = url, data, method
        self.headers = dict(headers)

    def add_header(self, name, value):
        self.headers[name] = value

    def get_method(self):
        return self.method or ("GET" if self.data is None else "POST")


def urlopen(url, data=None, timeout=30, context=None):
    request = url if isinstance(url, Request) else Request(url, data)
    where, method, data = request.full_url, request.get_method(), request.data if data is None else data
    headers = dict(request.headers)
    if not any(k.lower() == "user-agent" for k in headers):
        headers["User-Agent"] = AGENT
    headers["Connection"] = "close"
    if data is not None and not any(k.lower() == "content-type" for k in headers):
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    for _ in range(10):
        parts = urlsplit(where)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise URLError(f"unknown url type: {parts.scheme or where}")
        if parts.scheme == "https":
            connection = http.client.HTTPSConnection(parts.hostname, parts.port, timeout, context=context)
        else:
            connection = http.client.HTTPConnection(parts.hostname, parts.port, timeout)
        try:
            connection.request(method, (parts.path or "/") + ("?" + parts.query if parts.query else ""), data, headers)
            answer = connection.getresponse()
        except OSError as e:
            connection.close()
            raise URLError(e)
        except BaseException:
            connection.close()
            raise
        answer.url = where
        if answer.status in (301, 302, 303, 307, 308) and answer.getheader("Location"):
            answer.close()
            target = urljoin(where, answer.getheader("Location"))
            if parts.scheme == "https" and urlsplit(target).netloc != parts.netloc:     # not for others to see
                headers = {k: v for k, v in headers.items() if k.lower() not in ("authorization", "cookie")}
            where = target
            if answer.status in (301, 302, 303) and method != "HEAD":
                method, data = "GET", None
                headers = {k: v for k, v in headers.items() if k.lower() != "content-type"}
            continue
        if not 200 <= answer.status < 300:
            raise HTTPError(where, answer.status, answer.reason, answer.headers, answer)
        return answer
    raise URLError("too many redirections")


def urlretrieve(url, filename):
    with urlopen(url) as answer, open(filename, "wb") as f:
        while True:
            data = answer.read1()
            if not data:
                return filename, answer.headers
            f.write(data)


def url2pathname(path, **how):
    from urllib.parse import unquote
    return unquote(path[2:] if path.startswith("///") else path)


def pathname2url(path, **how):
    from urllib.parse import quote
    return quote(path)
