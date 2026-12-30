"""Rational numbers."""
from math import gcd


class Fraction:
    __slots__ = ("_n", "_d")

    def __init__(self, numerator=0, denominator=None):
        if denominator is None:
            if isinstance(numerator, str):
                numerator, denominator = _parse(numerator)
            elif isinstance(numerator, (int, float, Fraction)):
                numerator, denominator = numerator.as_integer_ratio()
            else:
                raise TypeError("argument should be a string or a Rational instance")
        else:
            a, b = numerator.as_integer_ratio()
            c, d = denominator.as_integer_ratio()
            numerator, denominator = a * d, b * c
        if not denominator:
            raise ZeroDivisionError("Fraction(%d, 0)" % numerator)
        g = gcd(numerator, denominator)
        if denominator < 0:
            g = -g
        self._n = numerator // g
        self._d = denominator // g

    @classmethod
    def from_float(cls, x):
        return cls(x)

    from_decimal = from_float

    @property
    def numerator(self):
        return self._n

    @property
    def denominator(self):
        return self._d

    def as_integer_ratio(self):
        return self._n, self._d

    def is_integer(self):
        return self._d == 1

    def limit_denominator(self, max_denominator=1000000):
        if max_denominator < 1:
            raise ValueError("max_denominator should be at least 1")
        if self._d <= max_denominator:
            return Fraction(self)
        p0, q0, p1, q1 = 0, 1, 1, 0
        n, d = self._n, self._d
        while True:
            a = n // d
            q2 = q0 + a * q1
            if q2 > max_denominator:
                break
            p0, q0, p1, q1 = p1, q1, p0 + a * p1, q2
            n, d = d, n - a * d
        k = (max_denominator - q0) // q1
        if 2 * d * (q0 + k * q1) <= self._d:
            return Fraction(p1, q1)
        return Fraction(p0 + k * p1, q0 + k * q1)

    def __repr__(self):
        return "Fraction(%d, %d)" % (self._n, self._d)

    def __str__(self):
        return str(self._n) if self._d == 1 else "%d/%d" % (self._n, self._d)

    def __format__(self, spec):
        return format(float(self), spec) if spec and spec[-1] in "eEfFgG%" else format(str(self), spec)

    def __hash__(self):
        return hash(self._n) if self._d == 1 else hash(float(self))

    def _op(self, other, exact, real):
        if isinstance(other, (int, Fraction)):
            return exact(self._n, self._d, *other.as_integer_ratio())
        if isinstance(other, (float, complex)):
            return real(float(self), other)
        return NotImplemented

    def __add__(self, other):
        return self._op(other, lambda a, b, c, d: Fraction(a * d + c * b, b * d), lambda a, b: a + b)

    __radd__ = __add__

    def __sub__(self, other):
        return self._op(other, lambda a, b, c, d: Fraction(a * d - c * b, b * d), lambda a, b: a - b)

    def __rsub__(self, other):
        return self._op(other, lambda a, b, c, d: Fraction(c * b - a * d, b * d), lambda a, b: b - a)

    def __mul__(self, other):
        return self._op(other, lambda a, b, c, d: Fraction(a * c, b * d), lambda a, b: a * b)

    __rmul__ = __mul__

    def __truediv__(self, other):
        return self._op(other, lambda a, b, c, d: Fraction(a * d, b * c), lambda a, b: a / b)

    def __rtruediv__(self, other):
        return self._op(other, lambda a, b, c, d: Fraction(c * b, d * a), lambda a, b: b / a)

    def __floordiv__(self, other):
        return self._op(other, lambda a, b, c, d: a * d // (b * c), lambda a, b: a // b)

    def __rfloordiv__(self, other):
        return self._op(other, lambda a, b, c, d: c * b // (d * a), lambda a, b: b // a)

    def __mod__(self, other):
        return self._op(other, lambda a, b, c, d: Fraction(a * d % (c * b), b * d), lambda a, b: a % b)

    def __rmod__(self, other):
        return self._op(other, lambda a, b, c, d: Fraction(c * b % (a * d), b * d), lambda a, b: b % a)

    def __divmod__(self, other):
        return self // other, self % other

    def __pow__(self, other):
        if isinstance(other, Fraction) and other._d == 1:
            other = other._n
        if isinstance(other, int):
            if other >= 0:
                return Fraction(self._n ** other, self._d ** other)
            return Fraction(self._d ** -other, self._n ** -other)
        return float(self) ** float(other)

    def __rpow__(self, other):
        return other ** (self._n if self._d == 1 else float(self))

    def __neg__(self):
        return Fraction(-self._n, self._d)

    def __pos__(self):
        return Fraction(self._n, self._d)

    def __abs__(self):
        return Fraction(abs(self._n), self._d)

    def __bool__(self):
        return self._n != 0

    def __int__(self):
        return self._n // self._d if self._n >= 0 else -(-self._n // self._d)

    __trunc__ = __int__

    def __float__(self):
        return self._n / self._d

    def __floor__(self):
        return self._n // self._d

    def __ceil__(self):
        return -(-self._n // self._d)

    def __round__(self, ndigits=None):
        if ndigits is None:
            q, r = divmod(self._n, self._d)
            if 2 * r > self._d or (2 * r == self._d and q & 1):
                q += 1
            return q
        shift = 10 ** abs(ndigits)
        return Fraction(round(self * shift), shift) if ndigits > 0 else Fraction(round(self / shift) * shift)

    def __eq__(self, other):
        return self._op(other, lambda a, b, c, d: a == c and b == d, lambda a, b: a == b)

    def __lt__(self, other):
        return self._op(other, lambda a, b, c, d: a * d < c * b, lambda a, b: a < b)

    def __le__(self, other):
        return self._op(other, lambda a, b, c, d: a * d <= c * b, lambda a, b: a <= b)

    def __gt__(self, other):
        return self._op(other, lambda a, b, c, d: a * d > c * b, lambda a, b: a > b)

    def __ge__(self, other):
        return self._op(other, lambda a, b, c, d: a * d >= c * b, lambda a, b: a >= b)


def _parse(text):
    try:
        s = text.strip()
        if "/" in s:
            n, d = s.split("/")
            if d[:1] in "+- " or n[-1:] == " ":
                raise ValueError
            return int(n), int(d)
        s = s.lower()
        s, _, e = s.partition("e")
        whole, _, part = s.partition(".")
        n = int(whole + part)
        e = int(e or 0) - len(part)
        return (n * 10 ** e, 1) if e >= 0 else (n, 10 ** -e)
    except ValueError:
        raise ValueError("Invalid literal for Fraction: %r" % text) from None
