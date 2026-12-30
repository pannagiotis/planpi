"""Digests. sha256 is built in; the others are in Python, and slow for large data."""
from uhashlib import sha256 as _sha256
from binascii import hexlify
from struct import pack, unpack

algorithms_guaranteed = algorithms_available = {"md5", "sha1", "sha224", "sha256", "sha384", "sha512"}

_K5 = _R5 = _K512 = _K256 = None


def _primes(n):
    out = []
    i = 2
    while len(out) < n:
        if all([i % p for p in out]):
            out.append(i)
        i += 1
    return out


def _root_bits(p, power, bits):
    # The first bits of the fractional part of the square or cube root of p.
    n = p << power * bits
    x = 1 << (n.bit_length() + power - 1) // power
    while True:
        y = ((power - 1) * x + n // x ** (power - 1)) // power
        if y >= x:
            return x & (1 << bits) - 1
        x = y


def _md5(h, block):
    global _K5, _R5
    if _K5 is None:
        from math import sin
        _K5 = [int(abs(sin(i + 1)) * 4294967296) for i in range(64)]
        _R5 = [7, 12, 17, 22] * 4 + [5, 9, 14, 20] * 4 + [4, 11, 16, 23] * 4 + [6, 10, 15, 21] * 4
    w = unpack("<16I", block)
    a, b, c, d = h
    for i in range(64):
        if i < 16:
            f = b & c | ~b & d
            g = i
        elif i < 32:
            f = d & b | ~d & c
            g = 5 * i + 1 & 15
        elif i < 48:
            f = b ^ c ^ d
            g = 3 * i + 5 & 15
        else:
            f = c ^ (b | ~d & 0xffffffff)
            g = 7 * i & 15
        f = f + a + _K5[i] + w[g] & 0xffffffff
        r = _R5[i]
        a, d, c, b = d, c, b, b + (f << r | f >> 32 - r) & 0xffffffff
    return [x + y & 0xffffffff for x, y in zip(h, (a, b, c, d))]


def _sha1(h, block):
    w = list(unpack(">16I", block))
    for i in range(16, 80):
        x = w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16]
        w.append((x << 1 | x >> 31) & 0xffffffff)
    a, b, c, d, e = h
    for i in range(80):
        if i < 20:
            f = (b & c | ~b & d) + 0x5a827999
        elif i < 40:
            f = (b ^ c ^ d) + 0x6ed9eba1
        elif i < 60:
            f = (b & c | b & d | c & d) + 0x8f1bbcdc
        else:
            f = (b ^ c ^ d) + 0xca62c1d6
        a, b, c, d, e = (a << 5 | a >> 27) + f + e + w[i] & 0xffffffff, a, (b << 30 | b >> 2) & 0xffffffff, c, d
    return [x + y & 0xffffffff for x, y in zip(h, (a, b, c, d, e))]


def _sha2(h, block, bits, k, s):
    mask = (1 << bits) - 1

    def r(x, n):
        return x >> n | x << bits - n
    w = list(unpack(">16I" if bits == 32 else ">16Q", block))
    for i in range(16, len(k)):
        x = w[i - 15]
        y = w[i - 2]
        w.append(w[i - 16] + ((r(x, s[0]) ^ r(x, s[1]) ^ x >> s[2]) & mask) + w[i - 7] + ((r(y, s[3]) ^ r(y, s[4]) ^ y >> s[5]) & mask) & mask)
    a, b, c, d, e, f, g, i = h
    for n in range(len(k)):
        t = i + ((r(e, s[9]) ^ r(e, s[10]) ^ r(e, s[11])) & mask) + (e & f ^ ~e & g) + k[n] + w[n]
        u = ((r(a, s[6]) ^ r(a, s[7]) ^ r(a, s[8])) & mask) + (a & b ^ a & c ^ b & c)
        a, b, c, d, e, f, g, i = t + u & mask, a, b, c, d + t & mask, e, f, g
    return [x + y & mask for x, y in zip(h, (a, b, c, d, e, f, g, i))]


def _sha512(h, block):
    global _K512
    if _K512 is None:
        _K512 = [_root_bits(p, 3, 64) for p in _primes(80)]
    return _sha2(h, block, 64, _K512, (1, 8, 7, 19, 61, 6, 28, 34, 39, 14, 18, 41))


def _sha224(h, block):
    global _K256
    if _K256 is None:
        _K256 = [_root_bits(p, 3, 32) for p in _primes(64)]
    return _sha2(h, block, 32, _K256, (7, 18, 3, 17, 19, 10, 2, 13, 22, 6, 11, 25))


class _Hash:
    def __init__(self, name, function, start, size, block_size, word):
        self.name = name
        self.digest_size = size
        self.block_size = block_size
        self._function = function
        self._h = start
        self._word = word
        self._rest = b""
        self._length = 0

    def update(self, data):
        if isinstance(data, str):
            raise TypeError("Strings must be encoded before hashing")
        data = self._rest + bytes(data)
        self._length += len(data) - len(self._rest)
        n = self.block_size
        end = len(data) - len(data) % n
        for i in range(0, end, n):
            self._h = self._function(self._h, data[i:i + n])
        self._rest = data[end:]

    def digest(self):
        n = self.block_size
        little = self.name == "md5"
        bits = self._length * 8
        tail = self._rest + b"\x80"
        size = n // 8
        tail += bytes(-(len(tail) + size) % n) + bits.to_bytes(size, "little" if little else "big")
        h = self._h
        for i in range(0, len(tail), n):
            h = self._function(h, tail[i:i + n])
        return pack(("<" if little else ">") + str(len(h)) + self._word, *h)[:self.digest_size]

    def hexdigest(self):
        return hexlify(self.digest()).decode()

    def copy(self):
        h = _Hash(self.name, self._function, self._h, self.digest_size, self.block_size, self._word)
        h._rest = self._rest
        h._length = self._length
        return h


class _Hash256:
    name = "sha256"
    digest_size = 32
    block_size = 64

    def __init__(self):
        self._data = []

    def update(self, data):
        if isinstance(data, str):
            raise TypeError("Strings must be encoded before hashing")
        self._data.append(bytes(data))
        if len(self._data) > 64:
            self._data = [b"".join(self._data)]

    def digest(self):
        h = _sha256()
        for d in self._data:
            h.update(d)
        return h.digest()

    def hexdigest(self):
        return hexlify(self.digest()).decode()

    def copy(self):
        h = _Hash256()
        h._data = self._data[:]
        return h


def new(name, data=b"", *, usedforsecurity=True):
    name = name.lower().replace("-", "")
    if name == "sha256":
        h = _Hash256()
    elif name == "md5":
        h = _Hash(name, _md5, [0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476], 16, 64, "I")
    elif name == "sha1":
        h = _Hash(name, _sha1, [0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476, 0xc3d2e1f0], 20, 64, "I")
    elif name == "sha224":
        h = _Hash(name, _sha224, [_root_bits(p, 2, 64) & 0xffffffff for p in _primes(16)[8:]], 28, 64, "I")
    elif name == "sha384":
        h = _Hash(name, _sha512, [_root_bits(p, 2, 64) for p in _primes(16)[8:]], 48, 128, "Q")
    elif name == "sha512":
        h = _Hash(name, _sha512, [_root_bits(p, 2, 64) for p in _primes(8)], 64, 128, "Q")
    else:
        raise ValueError("unsupported hash type " + name)
    if data:
        h.update(data)
    return h


def md5(data=b"", **kw): return new("md5", data)
def sha1(data=b"", **kw): return new("sha1", data)
def sha224(data=b"", **kw): return new("sha224", data)
def sha256(data=b"", **kw): return new("sha256", data)
def sha384(data=b"", **kw): return new("sha384", data)
def sha512(data=b"", **kw): return new("sha512", data)


def file_digest(file, name):
    h = new(name) if isinstance(name, str) else name()
    while True:
        data = file.read(65536)
        if not data:
            return h
        h.update(data)
