"""Punycode (RFC 3492): text as letters of ASCII, for names on the internet."""


def _digit(n):
    return chr(n + 97 if n < 26 else n + 22)


def _adapt(delta, first, count):
    delta = delta // 700 if first else delta // 2
    delta += delta // count
    k = 0
    while delta > 455:
        delta //= 35
        k += 36
    return k + 36 * delta // (delta + 38)


def _limit(k, bias):
    return min(max(k - bias, 1), 26)


def punycode_encode(text):
    out = [c for c in text if ord(c) < 128]
    done = basic = len(out)
    if basic:
        out.append("-")
    n, delta, bias = 128, 0, 72
    while done < len(text):
        m = min([ord(c) for c in text if ord(c) >= n])
        delta += (m - n) * (done + 1)
        n = m
        for c in text:
            if ord(c) < n:
                delta += 1
            elif ord(c) == n:
                q, k = delta, 36
                while q >= _limit(k, bias):
                    t = _limit(k, bias)
                    out.append(_digit(t + (q - t) % (36 - t)))
                    q = (q - t) // (36 - t)
                    k += 36
                out.append(_digit(q))
                bias = _adapt(delta, done == basic, done + 1)
                delta = 0
                done += 1
        delta += 1
        n += 1
    return "".join(out).encode("ascii")


def punycode_decode(data, errors="strict"):
    text = bytes(data).decode("ascii", errors)
    at = text.rfind("-")
    out = list(text[:at]) if at > 0 else []
    rest = text[at + 1:].lower()
    n, i, bias, p = 128, 0, 72, 0
    while p < len(rest):
        old, w, k = i, 1, 36
        while True:
            c = ord(rest[p]) if p < len(rest) else 0
            digit = c - 97 if 97 <= c <= 122 else c - 22 if 48 <= c <= 57 else None
            if digit is None:
                raise UnicodeError("incomplete punycode string" if not c else "Invalid extended code point '%s'" % rest[p])
            p += 1
            i += digit * w
            t = _limit(k, bias)
            if digit < t:
                break
            w *= 36 - t
            k += 36
        bias = _adapt(i - old, old == 0, len(out) + 1)
        n += i // (len(out) + 1)
        i %= len(out) + 1
        if n > 0x10ffff:
            raise UnicodeError("Invalid character U+%x" % n)
        out.insert(i, chr(n))
        i += 1
    return "".join(out)
