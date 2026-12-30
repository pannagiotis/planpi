"""Statistics, calculated exactly with fractions."""
from fractions import Fraction
from math import sqrt, exp, log, erf, fsum


class StatisticsError(ValueError):
    pass


def _exact(data):
    data = list(data)
    kind = int
    for x in data:
        if isinstance(x, float):
            kind = float
        elif isinstance(x, Fraction) and kind is int:
            kind = Fraction
    return data, sum([Fraction(x) for x in data], Fraction(0)), kind


def _back(value, kind):
    if kind is Fraction:
        return value
    if kind is int and value.denominator == 1:
        return value.numerator
    return float(value)


def mean(data):
    data, total, kind = _exact(data)
    if not data:
        raise StatisticsError("mean requires at least one data point")
    return _back(total / len(data), kind)


def fmean(data, weights=None):
    data = [float(x) for x in data]
    if not data:
        raise StatisticsError("fmean requires at least one data point")
    if weights is None:
        return fsum(data) / len(data)
    weights = list(weights)
    if len(weights) != len(data):
        raise StatisticsError("data and weights must be the same length")
    return fsum([a * b for a, b in zip(data, weights)]) / fsum(weights)


def geometric_mean(data):
    data = list(data)
    if not data or min(data) <= 0:
        raise StatisticsError("No negative inputs allowed" if data and min(data) < 0 else "Must have a non-empty dataset")
    return exp(fmean([log(x) for x in data]))


def harmonic_mean(data, weights=None):
    data = list(data)
    if not data:
        raise StatisticsError("harmonic_mean requires at least one data point")
    if min(data) < 0:
        raise StatisticsError("harmonic mean does not support negative values")
    if 0 in data:
        return 0
    weights = [1] * len(data) if weights is None else list(weights)
    kind = _exact(data)[2]
    return _back(sum([Fraction(w) for w in weights]) / sum([Fraction(w) / Fraction(x) for w, x in zip(weights, data)]), float if kind is int else kind)


def _middle(data):
    data = sorted(data)
    if not data:
        raise StatisticsError("no median for empty data")
    return data, len(data) // 2


def median(data):
    data, i = _middle(data)
    return data[i] if len(data) % 2 else (data[i - 1] + data[i]) / 2


def median_low(data):
    data, i = _middle(data)
    return data[i] if len(data) % 2 else data[i - 1]


def median_high(data):
    data, i = _middle(data)
    return data[i]


def multimode(data):
    counts = {}
    for x in data:
        counts[x] = counts.get(x, 0) + 1
    top = max(counts.values()) if counts else 0
    return [x for x, n in counts.items() if n == top]


def mode(data):
    found = multimode(data)
    if not found:
        raise StatisticsError("no mode for empty data")
    return found[0]


def _squares(data, center):
    data, total, kind = _exact(data)
    c = Fraction(center) if center is not None else total / len(data) if data else None
    return len(data), (sum([(Fraction(x) - c) ** 2 for x in data], Fraction(0)) if data else None), kind


def variance(data, xbar=None):
    n, ss, kind = _squares(data, xbar)
    if n < 2:
        raise StatisticsError("variance requires at least two data points")
    return _back(ss / (n - 1), kind)


def pvariance(data, mu=None):
    n, ss, kind = _squares(data, mu)
    if n < 1:
        raise StatisticsError("pvariance requires at least one data point")
    return _back(ss / n, kind)


def _root(x):
    # The square root of a fraction, correct to the last bit.
    from math import isqrt
    n, d = x.numerator, x.denominator
    if not n:
        return 0.0
    shift = 2 * max(0, 110 - (n.bit_length() - d.bit_length()) // 2)
    r = isqrt((n << shift) // d)
    return (r | 1) / (1 << shift // 2)


def stdev(data, xbar=None):
    n, ss, kind = _squares(data, xbar)
    if n < 2:
        raise StatisticsError("stdev requires at least two data points")
    return _root(ss / (n - 1))


def pstdev(data, mu=None):
    n, ss, kind = _squares(data, mu)
    if n < 1:
        raise StatisticsError("pstdev requires at least one data point")
    return _root(ss / n)


def quantiles(data, *, n=4, method="exclusive"):
    if n < 1:
        raise StatisticsError("n must be at least 1")
    data = sorted(data)
    ld = len(data)
    if ld < 2:
        if ld == 1:
            return data * (n - 1)
        raise StatisticsError("must have at least one data point")
    out = []
    if method == "inclusive":
        m = ld - 1
        for i in range(1, n):
            j, delta = divmod(i * m, n)
            out.append((data[j] * (n - delta) + data[j + 1] * delta) / n)
        return out
    if method != "exclusive":
        raise ValueError("Unknown method: %r" % method)
    m = ld + 1
    for i in range(1, n):
        j = min(max(i * m // n, 1), ld - 1)
        delta = i * m - j * n
        out.append((data[j - 1] * (n - delta) + data[j] * delta) / n)
    return out


def covariance(x, y):
    x, y = list(x), list(y)
    n = len(x)
    if len(y) != n:
        raise StatisticsError("covariance requires that both inputs have same number of data points")
    if n < 2:
        raise StatisticsError("covariance requires at least two data points")
    a, b = fsum(x) / n, fsum(y) / n
    return fsum([(i - a) * (j - b) for i, j in zip(x, y)]) / (n - 1)


def correlation(x, y):
    x, y = list(x), list(y)
    try:
        return covariance(x, y) / sqrt(covariance(x, x) * covariance(y, y))
    except ZeroDivisionError:
        raise StatisticsError("at least one of the inputs is constant") from None


def linear_regression(x, y, *, proportional=False):
    from collections import namedtuple
    x, y = list(x), list(y)
    if proportional:
        slope = fsum([a * b for a, b in zip(x, y)]) / fsum([a * a for a in x])
        intercept = 0.0
    else:
        slope = covariance(x, y) / covariance(x, x)
        intercept = fmean(y) - slope * fmean(x)
    return namedtuple("LinearRegression", "slope intercept")(slope, intercept)


class NormalDist:
    def __init__(self, mu=0.0, sigma=1.0):
        if sigma < 0:
            raise StatisticsError("sigma must be non-negative")
        self.mean = self.median = self.mode = float(mu)
        self.stdev = float(sigma)

    @classmethod
    def from_samples(cls, data):
        data = list(data)
        return cls(fmean(data), stdev(data))

    @property
    def variance(self):
        return self.stdev ** 2

    def pdf(self, x):
        v = self.stdev ** 2
        return exp((x - self.mean) ** 2 / (-2.0 * v)) / sqrt(6.283185307179586 * v)

    def cdf(self, x):
        return 0.5 * (1.0 + erf((x - self.mean) / (self.stdev * 1.4142135623730951)))

    def zscore(self, x):
        return (x - self.mean) / self.stdev

    def __repr__(self):
        return "NormalDist(mu=%r, sigma=%r)" % (self.mean, self.stdev)
