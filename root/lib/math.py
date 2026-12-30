"""Mathematical functions: those built into the interpreter, and more in Python."""
from umath import *
from umath import log as _log, factorial as _factorial, sqrt as _sqrt


def _int(x):
    if isinstance(x, int):
        return x
    if hasattr(x, "__index__"):
        return x.__index__()
    raise TypeError("'%s' object cannot be interpreted as an integer" % type(x).__name__)


def log(x, base=None):
    if isinstance(x, int) and x > 0 and x.bit_length() > 1000:  # too large for a float
        shift = x.bit_length() - 64
        value = _log(x >> shift) + shift * _log(2)
    else:
        value = _log(x)
    return value if base is None else value / log(base)


def factorial(n):
    if n < 0:
        raise ValueError("factorial() not defined for negative values")
    return _factorial(_int(n))


def gcd(*args):
    a = 0
    for b in args:
        b = abs(_int(b))
        while b:
            a, b = b, a % b
    return a


def lcm(*args):
    a = 1
    for b in args:
        if not _int(b):
            return 0
        a = a // gcd(a, b) * abs(b)
    return a


def isqrt(n):
    n = _int(n)
    if n < 0:
        raise ValueError("isqrt() argument must be nonnegative")
    if not n:
        return 0
    x = 1 << (n.bit_length() + 1) // 2
    while True:
        y = (x + n // x) >> 1
        if y >= x:
            return x
        x = y


def comb(n, k):
    n = _int(n)
    k = _int(k)
    if n < 0 or k < 0:
        raise ValueError("%s must be a non-negative integer" % ("n" if n < 0 else "k"))
    if k > n:
        return 0
    k = min(k, n - k)
    r = 1
    for i in range(1, k + 1):
        r = r * (n - k + i) // i
    return r


def perm(n, k=None):
    n = _int(n)
    k = n if k is None else _int(k)
    if n < 0 or k < 0:
        raise ValueError("%s must be a non-negative integer" % ("n" if n < 0 else "k"))
    if k > n:
        return 0
    r = 1
    for i in range(n - k + 1, n + 1):
        r *= i
    return r


def prod(iterable, *, start=1):
    for x in iterable:
        start *= x
    return start


def fsum(seq):
    """The exact sum, rounded once."""
    parts = []
    special = 0.0
    for x in seq:
        x = float(x)
        if not isfinite(x):
            special += x
            continue
        i = 0
        for y in parts:
            if abs(x) < abs(y):
                x, y = y, x
            hi = x + y
            lo = y - (hi - x)
            if lo:
                parts[i] = lo
                i += 1
            x = hi
        parts[i:] = [x]
    if special:
        return special
    if special != special:
        raise ValueError("-inf + inf in fsum")
    n = len(parts)
    if not n:
        return 0.0
    n -= 1
    hi = parts[n]
    lo = 0.0
    while n > 0:
        x = hi
        n -= 1
        y = parts[n]
        hi = x + y
        lo = y - (hi - x)
        if lo:
            break
    if n > 0 and (lo < 0) == (parts[n - 1] < 0):
        y = lo * 2.0
        x = hi + y
        if y == x - hi:
            hi = x
    return hi


def sumprod(p, q):
    p = list(p)
    q = list(q)
    if len(p) != len(q):
        raise ValueError("Inputs are not the same length")
    items = [a * b for a, b in zip(p, q)]
    return fsum(items) if any([isinstance(i, float) for i in items]) else sum(items)


def hypot(*coordinates):
    c = [abs(float(x)) for x in coordinates]
    top = max(c) if c else 0.0
    if inf in c:
        return inf
    if not top or top != top:
        return top
    e = frexp(top)[1]  # a power of two, so that nothing is rounded
    c = [ldexp(x, -e) for x in c]
    x = _sqrt(fsum([v * v for v in c]))
    if x:  # one more step from the square root, as each square was rounded
        n, d = x.as_integer_ratio()
        top = max(v.as_integer_ratio()[1] for v in c + [x])
        total = sum(int(v * top) ** 2 for v in c)
        own = n * top // d
        x += (total - own * own) / (2 * own * top)
    return ldexp(x, e)


def dist(p, q):
    p = tuple(p)
    q = tuple(q)
    if len(p) != len(q):
        raise ValueError("both points must have the same number of dimensions")
    return hypot(*[a - b for a, b in zip(p, q)])


def log1p(x):
    x = float(x)
    if x <= -1:
        raise ValueError("math domain error")
    u = 1.0 + x
    if u == 1.0 or isinf(x):
        return x
    return _log(u) - ((u - 1.0) - x) / u


def exp2(x):
    return pow(2.0, x)


def cbrt(x):
    x = float(x)
    if not x or not isfinite(x):
        return x
    r = copysign(pow(abs(x), 1 / 3), x)
    r -= (r * r * r - x) / (3 * r * r)
    n = float(round(r))
    return n if n * n * n == x else r


def remainder(x, y):
    x = float(x)
    y = float(y)
    if x != x or y != y:
        return nan
    if isinf(x) or not y:
        raise ValueError("math domain error")
    if isinf(y):
        return x
    y = abs(y)
    r = fmod(abs(x), y)
    c = y - r
    if r > c:
        r = -c
    elif r == c:
        r = r - 2.0 * fmod(0.5 * (abs(x) - r), y)
    return copysign(1.0, x) * r


def ulp(x):
    x = abs(float(x))
    if not isfinite(x):
        return x
    return max(ldexp(1.0, frexp(x)[1] - 53), 5e-324) if x else 5e-324


def nextafter(x, y, *, steps=1):
    from struct import pack, unpack
    x = float(x)
    y = float(y)
    if x != x or y != y:
        return nan
    for _ in range(steps):
        if x == y:
            return y
        if not x:
            x = copysign(5e-324, y)
            continue
        n = unpack("<q", pack("<d", x))[0]
        n += 1 if (y > x) == (x > 0) else -1
        x = unpack("<d", pack("<q", n))[0]
    return x


def fma(x, y, z):
    if not (isfinite(x) and isfinite(y) and isfinite(z)):
        return x * y + z
    a, b = float(x).as_integer_ratio()
    c, d = float(y).as_integer_ratio()
    e, f = float(z).as_integer_ratio()
    return (a * c * f + e * b * d) / (b * d * f)
