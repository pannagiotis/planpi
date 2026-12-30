"""Random numbers: the same ones as CPython for the same seed. Not for secrets."""
import _mt
from math import log as _log, exp as _exp, sqrt as _sqrt, cos as _cos, sin as _sin, pi as _pi, floor as _floor
from urandom import getrandbits as _entropy



class Random:
    def __init__(self, x=None):
        self._state = bytearray(2500)
        self.seed(x)

    def seed(self, a=None, version=2):
        self.gauss_next = None
        if a is None:
            a = _entropy(32) << 32 | _entropy(32)
        elif isinstance(a, (str, bytes, bytearray)):
            from hashlib import sha512
            a = a.encode() if isinstance(a, str) else bytes(a)
            a = int.from_bytes(a + sha512(a).digest(), "big")
        elif isinstance(a, float):
            a = hash(a)
        elif not isinstance(a, int):
            raise TypeError("The only supported seed types are:\nNone, int, float, str, bytes, and bytearray.")
        a = abs(a)
        _mt.seed(self._state, a.to_bytes(max(1, (a.bit_length() + 31) // 32) * 4, "little"))

    def getstate(self):
        from struct import unpack
        return 3, unpack("<625I", self._state), self.gauss_next

    def setstate(self, state):
        from struct import pack
        version, words, self.gauss_next = state
        if version != 3 or len(words) != 625:
            raise ValueError("state vector is not of the right kind")
        self._state[:] = pack("<625I", *words)

    def random(self):
        return _mt.random(self._state)

    def getrandbits(self, k):
        return _mt.bits(self._state, k)

    def randbytes(self, n):
        return self.getrandbits(n * 8).to_bytes(n, "little")

    def _randbelow(self, n):
        if n < 0x40000000:
            return _mt.below(self._state, n)
        k = n.bit_length()
        r = _mt.bits(self._state, k)
        while r >= n:
            r = _mt.bits(self._state, k)
        return r

    def randrange(self, start, stop=None, step=1):
        if stop is None:
            start, stop = 0, start
        width = stop - start
        if not step:
            raise ValueError("zero step for randrange()")
        n = width if step == 1 else (width + step + (-1 if step > 0 else 1)) // step
        if n <= 0:
            raise ValueError("empty range in randrange(%d, %d%s)" % (start, stop, "" if step == 1 else ", %d" % step))
        return start + step * self._randbelow(n)

    def randint(self, a, b):
        if b < a:
            raise ValueError("empty range in randrange(%d, %d)" % (a, b + 1))
        return a + self._randbelow(b - a + 1)

    def choice(self, seq):
        if not len(seq):
            raise IndexError("Cannot choose from an empty sequence")
        return seq[self._randbelow(len(seq))]

    def shuffle(self, x):
        below = self._randbelow
        for i in range(len(x) - 1, 0, -1):
            j = below(i + 1)
            x[i], x[j] = x[j], x[i]

    def sample(self, population, k, *, counts=None):
        if isinstance(population, (set, frozenset, dict)):
            raise TypeError("Population must be a sequence.  For dicts or sets, use sorted(d).")
        if counts is not None:
            population = [x for x, n in zip(population, counts) for _ in range(n)]
        n = len(population)
        if not 0 <= k <= n:
            raise ValueError("Sample larger than population or is negative")
        below = self._randbelow
        out = [None] * k
        setsize = 21
        if k > 5:
            size = 1
            while size < k * 3:
                size *= 4
            setsize += size
        if n <= setsize:
            pool = list(population)
            for i in range(k):
                j = below(n - i)
                out[i] = pool[j]
                pool[j] = pool[n - i - 1]
        else:
            chosen = set()
            for i in range(k):
                j = below(n)
                while j in chosen:
                    j = below(n)
                chosen.add(j)
                out[i] = population[j]
        return out

    def choices(self, population, weights=None, *, cum_weights=None, k=1):
        n = len(population)
        if cum_weights is None:
            if weights is None:
                return [population[_floor(self.random() * n)] for _ in range(k)]
            cum_weights = []
            total = 0
            for w in weights:
                total += w
                cum_weights.append(total)
        elif weights is not None:
            raise TypeError("Cannot specify both weights and cumulative weights")
        if len(cum_weights) != n:
            raise ValueError("The number of weights does not match the population")
        total = cum_weights[-1] + 0.0
        if total <= 0.0:
            raise ValueError("Total of weights must be greater than zero")
        from bisect import bisect_right
        return [population[min(bisect_right(cum_weights, self.random() * total), n - 1)] for _ in range(k)]

    def uniform(self, a, b):
        return a + (b - a) * self.random()

    def triangular(self, low=0.0, high=1.0, mode=None):
        u = self.random()
        if high == low:
            return low
        c = 0.5 if mode is None else (mode - low) / (high - low)
        if u > c:
            u, c, low, high = 1.0 - u, 1.0 - c, high, low
        return low + (high - low) * _sqrt(u * c)

    def normalvariate(self, mu=0.0, sigma=1.0):
        while True:
            u1 = self.random()
            u2 = 1.0 - self.random()
            z = 1.7155277699214135 * (u1 - 0.5) / u2
            if z * z / 4.0 <= -_log(u2):
                return mu + z * sigma

    def gauss(self, mu=0.0, sigma=1.0):
        z = self.gauss_next
        self.gauss_next = None
        if z is None:
            x = self.random() * 2.0 * _pi
            g = _sqrt(-2.0 * _log(1.0 - self.random()))
            z = _cos(x) * g
            self.gauss_next = _sin(x) * g
        return mu + z * sigma

    def lognormvariate(self, mu=0.0, sigma=1.0):
        return _exp(self.normalvariate(mu, sigma))

    def expovariate(self, lambd=1.0):
        return -_log(1.0 - self.random()) / lambd

    def paretovariate(self, alpha):
        return (1.0 - self.random()) ** (-1.0 / alpha)

    def weibullvariate(self, alpha, beta):
        return alpha * (-_log(1.0 - self.random())) ** (1.0 / beta)


_own = Random()
seed = _own.seed
getstate = _own.getstate
setstate = _own.setstate
random = _own.random
getrandbits = _own.getrandbits
randbytes = _own.randbytes
randrange = _own.randrange
randint = _own.randint
choice = _own.choice
shuffle = _own.shuffle
sample = _own.sample
choices = _own.choices
uniform = _own.uniform
triangular = _own.triangular
normalvariate = _own.normalvariate
gauss = _own.gauss
lognormvariate = _own.lognormvariate
expovariate = _own.expovariate
paretovariate = _own.paretovariate
weibullvariate = _own.weibullvariate
