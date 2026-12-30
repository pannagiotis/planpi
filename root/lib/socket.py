"""Network connections. Only IPv4."""
from _socket import socket, gaierror, lookup as _lookup

AF_UNSPEC, AF_INET, AF_INET6 = 0, 2, 10
SOCK_STREAM, SOCK_DGRAM, SOCK_RAW = 1, 2, 3     # SOCK_RAW: only pings
IPPROTO_IP, IPPROTO_ICMP, IPPROTO_TCP, IPPROTO_UDP = 0, 1, 6, 17
SOL_SOCKET, SO_REUSEADDR, SO_ERROR, SO_BROADCAST, SO_KEEPALIVE, SO_REUSEPORT = 1, 2, 4, 6, 9, 15
TCP_NODELAY, MSG_PEEK, SOMAXCONN, INADDR_ANY = 1, 2, 8, 0
SHUT_RD, SHUT_WR, SHUT_RDWR = 0, 1, 2
error, timeout, herror = OSError, TimeoutError, OSError
SocketType = socket


def gethostname():
    return "planpi"


getfqdn = lambda name="": name or "planpi"


def gethostbyname(name):
    return _lookup(name)


_services = {"http": 80, "https": 443, "ftp": 21, "ssh": 22, "smtp": 25, "domain": 53}


def getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    if family not in (AF_UNSPEC, AF_INET):
        raise gaierror(-6, "address family not supported")
    if isinstance(port, str):
        port = int(port) if port.isdigit() else _services[port]
    address = _lookup(host or ("0.0.0.0" if flags & 1 else "127.0.0.1")), port or 0
    kinds = [(SOCK_STREAM, IPPROTO_TCP), (SOCK_DGRAM, IPPROTO_UDP)]
    return [(AF_INET, k, p, "", address) for k, p in kinds if type in (0, k)]


def create_connection(address, timeout=None, source_address=None):
    s = socket()
    try:
        if timeout is not None:
            s.settimeout(timeout)
        if source_address:
            s.bind(source_address)
        s.connect(address)
    except BaseException:
        s.close()
        raise
    return s


def create_server(address, family=AF_INET, backlog=None, reuse_port=False):
    s = socket()
    try:
        s.bind(address)
        s.listen(backlog or SOMAXCONN)
    except BaseException:
        s.close()
        raise
    return s


def inet_aton(text):
    parts = [int(p) for p in text.split(".")]
    if len(parts) != 4 or not all(0 <= p < 256 for p in parts):
        raise OSError("illegal IP address string passed to inet_aton")
    return bytes(parts)


def inet_ntoa(packed):
    if len(packed) != 4:
        raise OSError("packed IP wrong length")
    return ".".join(str(b) for b in packed)


def htons(n):
    return (n & 255) << 8 | n >> 8 & 255


def htonl(n):
    return int.from_bytes((n & 0xFFFFFFFF).to_bytes(4, "little"), "big")


ntohs, ntohl = htons, htonl
