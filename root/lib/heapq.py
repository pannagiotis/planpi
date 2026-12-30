"""Heaps in lists: the built-in heapq module, and the rest of CPython's in Python."""
from uheapq import heappush, heappop, heapify


def heappushpop(heap, item):
    if heap and heap[0] < item:
        item, heap[0] = heap[0], item
        _sift(heap)
    return item


def heapreplace(heap, item):
    out = heap[0]
    heap[0] = item
    _sift(heap)
    return out


def _sift(heap):
    n = len(heap)
    pos = 0
    item = heap[0]
    while 2 * pos + 1 < n:
        child = 2 * pos + 1
        if child + 1 < n and heap[child + 1] < heap[child]:
            child += 1
        if not heap[child] < item:
            break
        heap[pos] = heap[child]
        pos = child
    heap[pos] = item


def nlargest(n, iterable, key=None):
    return sorted(iterable, key=key, reverse=True)[:max(n, 0)]


def nsmallest(n, iterable, key=None):
    return sorted(iterable, key=key)[:max(n, 0)]


class _Item:
    def __init__(self, key, order, value, rest, reverse):
        self.key = key
        self.order = order
        self.value = value
        self.rest = rest
        self.reverse = reverse

    def __lt__(self, other):
        a, b = self.key, other.key
        if self.reverse:
            if b < a:
                return True
            if a < b:
                return False
        else:
            if a < b:
                return True
            if b < a:
                return False
        return self.order < other.order


def merge(*iterables, key=None, reverse=False):
    heap = []
    for order, it in enumerate(iterables):
        it = iter(it)
        for value in it:
            heap.append(_Item(value if key is None else key(value), order, value, it, reverse))
            break
    heapify(heap)
    while heap:
        first = heap[0]
        yield first.value
        for value in first.rest:
            first.value = value
            first.key = value if key is None else key(value)
            _sift(heap)
            break
        else:
            heappop(heap)
