# Plan Π: the built-in collections module plus defaultdict, Counter and others.
from ucollections import namedtuple
from .defaultdict import defaultdict


class OrderedDict(dict):
    def popitem(self, last=True):
        if last:
            return super().popitem()
        for k in self:
            return k, self.pop(k)
        raise KeyError("dictionary is empty")

    def move_to_end(self, key, last=True):
        value = self.pop(key)
        if last:
            self[key] = value
        else:
            rest = list(self.items())
            self.clear()
            self[key] = value
            self.update(rest)

    def copy(self):
        return OrderedDict(self)

    def __eq__(self, other):
        if isinstance(other, OrderedDict):
            return list(self.items()) == list(other.items())
        return super().__eq__(other)

    def __repr__(self):
        return "OrderedDict(%s)" % (dict(self.items()) if self else "")


class deque:
    _is_sequence_ = True  # for the match statement
    # The items are _list[_head:]; what is before _head is free room.
    def __init__(self, iterable=(), maxlen=None):
        if maxlen is not None and maxlen < 0:
            raise ValueError("maxlen must be non-negative")
        self._list = []
        self._head = 0
        self._max = maxlen
        self.extend(iterable)

    @property
    def maxlen(self):
        return self._max

    def append(self, x):
        self._list.append(x)
        if self._max is not None and len(self) > self._max:
            self.popleft()

    def appendleft(self, x):
        if self._head == 0:
            room = len(self._list) + 8
            self._list = [None] * room + self._list
            self._head = room
        self._head -= 1
        self._list[self._head] = x
        if self._max is not None and len(self) > self._max:
            self._list.pop()

    def pop(self):
        if len(self._list) == self._head:
            raise IndexError("pop from an empty deque")
        return self._list.pop()

    def popleft(self):
        l = self._list
        h = self._head
        if len(l) == h:
            raise IndexError("pop from an empty deque")
        x = l[h]
        l[h] = None
        h += 1
        if h > 16 and h * 2 > len(l):
            self._list = l[h:]
            h = 0
        self._head = h
        return x

    def extend(self, iterable):
        for x in list(iterable):
            self.append(x)

    def extendleft(self, iterable):
        for x in list(iterable):
            self.appendleft(x)

    def clear(self):
        self._list = []
        self._head = 0

    def copy(self):
        return deque(self, self._max)

    __copy__ = copy

    def _set(self, items):
        self._list = items
        self._head = 0

    def rotate(self, n=1):
        items = list(self)
        if items:
            n %= len(items)
            self._set(items[len(items) - n:] + items[:len(items) - n])

    def reverse(self):
        self._set(list(reversed(list(self))))

    def count(self, x):
        return list(self).count(x)

    def index(self, x, *where):
        return list(self).index(x, *where)

    def insert(self, i, x):
        if self._max is not None and len(self) >= self._max:
            raise IndexError("deque already at its maximum size")
        items = list(self)
        items.insert(i, x)
        self._set(items)

    def remove(self, x):
        items = list(self)
        items.remove(x)
        self._set(items)

    def _at(self, i):
        n = len(self)
        if not -n <= i < n:
            raise IndexError("deque index out of range")
        return self._head + (i + n if i < 0 else i)

    def __getitem__(self, i):
        return self._list[self._at(i)]

    def __setitem__(self, i, x):
        self._list[self._at(i)] = x

    def __delitem__(self, i):
        del self._list[self._at(i)]

    def __len__(self):
        return len(self._list) - self._head

    def __bool__(self):
        return len(self._list) > self._head

    def __iter__(self):
        for i in range(len(self)):
            yield self[i]

    def __reversed__(self):
        return reversed(list(self))

    def __contains__(self, x):
        return x in self._list[self._head:]

    def __eq__(self, other):
        return isinstance(other, deque) and list(self) == list(other)

    def __add__(self, other):
        return deque(list(self) + list(other), self._max)

    def __iadd__(self, other):
        self.extend(other)
        return self

    def __mul__(self, n):
        return deque(list(self) * n, self._max)

    def __repr__(self):
        if self._max is None:
            return "deque(%r)" % (list(self),)
        return "deque(%r, maxlen=%d)" % (list(self), self._max)


class Counter(dict):
    def __init__(self, iterable=None, **kw):
        super().__init__()
        self.update(iterable, **kw)

    def __missing__(self, key):
        return 0

    def __getitem__(self, key):
        return self.get(key, 0)

    def update(self, iterable=None, **kw):
        if iterable is not None:
            if hasattr(iterable, "items"):
                for k, v in iterable.items():
                    self[k] = self.get(k, 0) + v
            else:
                for k in iterable:
                    self[k] = self.get(k, 0) + 1
        if kw:
            self.update(kw)

    def subtract(self, iterable=None, **kw):
        for k, v in Counter(iterable, **kw).items():
            self[k] = self.get(k, 0) - v

    def most_common(self, n=None):
        items = sorted(self.items(), key=lambda kv: -kv[1])
        return items if n is None else items[:n]

    def elements(self):
        for k, v in self.items():
            for _ in range(v):
                yield k

    def total(self):
        return sum(self.values())

    def copy(self):
        return Counter(self)

    def _merge(self, keys, f):
        out = Counter()
        for k in keys:
            v = f(k)
            if v > 0:
                out[k] = v
        return out

    def _keys(self, other):
        return list(self.keys()) + [k for k in other if k not in self]

    def __add__(self, other):
        return self._merge(self._keys(other), lambda k: self[k] + other[k])

    def __sub__(self, other):
        return self._merge(self._keys(other), lambda k: self[k] - other[k])

    def __and__(self, other):
        return self._merge(self.keys(), lambda k: min(self[k], other[k]))

    def __or__(self, other):
        return self._merge(self._keys(other), lambda k: max(self[k], other[k]))

    def __repr__(self):
        if not self:
            return "Counter()"
        return "Counter({" + ", ".join("%r: %r" % kv for kv in self.most_common()) + "})"


class ChainMap:
    def __init__(self, *maps):
        self.maps = list(maps) or [{}]

    def __getitem__(self, key):
        for m in self.maps:
            if key in m:
                return m[key]
        raise KeyError(key)

    def get(self, key, default=None):
        return self[key] if key in self else default

    def __contains__(self, key):
        return any(key in m for m in self.maps)

    def __iter__(self):
        d = {}
        for m in reversed(self.maps):
            d.update(m)
        return iter(d)

    def __len__(self):
        return len(list(iter(self)))

    def keys(self):
        return list(iter(self))

    def values(self):
        return [self[k] for k in self]

    def items(self):
        return [(k, self[k]) for k in self]

    def __setitem__(self, key, value):
        self.maps[0][key] = value

    def __delitem__(self, key):
        del self.maps[0][key]

    def new_child(self, m=None):
        return ChainMap({} if m is None else m, *self.maps)

    @property
    def parents(self):
        return ChainMap(*self.maps[1:])


class UserDict:
    """A dict to derive classes from; the contents are in .data"""

    def __init__(self, dict=None, **kw):
        self.data = {}
        if dict is not None:
            self.update(dict)
        if kw:
            self.update(kw)

    def __len__(self):
        return len(self.data)

    def __getitem__(self, key):
        if key in self.data:
            return self.data[key]
        if hasattr(self.__class__, "__missing__"):
            return self.__class__.__missing__(self, key)
        raise KeyError(key)

    def __setitem__(self, key, item):
        self.data[key] = item

    def __delitem__(self, key):
        del self.data[key]

    def __iter__(self):
        return iter(self.data)

    def __contains__(self, key):
        return key in self.data

    def __repr__(self):
        return repr(self.data)

    def __eq__(self, other):
        return self.data == (other.data if isinstance(other, UserDict) else other)

    def __or__(self, other):
        new = self.copy()
        new.update(other)
        return new

    def __ior__(self, other):
        self.update(other)
        return self

    def copy(self):
        new = self.__class__.__new__(self.__class__)
        new.__dict__.update(self.__dict__)
        new.data = self.data.copy()
        return new

    def get(self, key, default=None):
        return self[key] if key in self else default

    def keys(self):
        return self.data.keys()

    def values(self):
        return [self[k] for k in self]

    def items(self):
        return [(k, self[k]) for k in self]

    def update(self, *other, **kw):
        for k, v in dict(*other, **kw).items():
            self[k] = v

    def setdefault(self, key, default=None):
        if key not in self:
            self[key] = default
            return default
        return self[key]

    def pop(self, key, *default):
        if key not in self and default:
            return default[0]
        value = self[key]
        del self[key]
        return value

    def popitem(self):
        for k in self:
            return k, self.pop(k)
        raise KeyError("dictionary is empty")

    def clear(self):
        for k in list(self):
            del self[k]

    @classmethod
    def fromkeys(cls, keys, value=None):
        new = cls()
        for k in keys:
            new[k] = value
        return new


class UserList(list):
    def __init__(self, initlist=None):
        super().__init__(initlist if initlist is not None else ())

    @property
    def data(self):
        return self


class UserString(str):
    @property
    def data(self):
        return str(self)
