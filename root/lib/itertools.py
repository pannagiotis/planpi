# Plan Π: the itertools module, written in Python.
import operator as _op


def count(start=0, step=1):
    while True:
        yield start
        start += step


def cycle(p):
    saved = []
    for x in p:
        yield x
        saved.append(x)
    while saved:
        yield from saved


def repeat(x, times=None):
    if times is None:
        while True:
            yield x
    for _ in range(times):
        yield x


class chain:
    def __init__(self, *iterables):
        self._it = self._chain(iterables)

    @staticmethod
    def _chain(iterables):
        for it in iterables:
            yield from it

    @classmethod
    def from_iterable(cls, iterables):
        return cls._chain(iterables)

    def __iter__(self):
        return self._it

    def __next__(self):
        return next(self._it)


def islice(p, *args):
    if len(args) == 1:
        start, stop, step = 0, args[0], 1
    else:
        start, stop = args[0] or 0, args[1]
        step = args[2] if len(args) > 2 and args[2] is not None else 1
    it = iter(p)
    i = 0
    wanted = start
    while stop is None or wanted < stop:
        while i <= wanted:
            try:
                x = next(it)
            except StopIteration:
                return
            i += 1
        yield x
        wanted += step
    while stop is not None and i < stop:
        try:
            next(it)
        except StopIteration:
            return
        i += 1


def tee(iterable, n=2):
    it = iter(iterable)
    queues = [[] for _ in range(n)]

    def gen(mine):
        while True:
            if not mine:
                try:
                    x = next(it)
                except StopIteration:
                    return
                for q in queues:
                    q.append(x)
            yield mine.pop(0)

    return tuple(gen(q) for q in queues)


def starmap(f, iterable):
    for args in iterable:
        yield f(*args)


def accumulate(iterable, func=_op.add, *, initial=None):
    it = iter(iterable)
    if initial is None:
        try:
            initial = next(it)
        except StopIteration:
            return
    yield initial
    for x in it:
        initial = func(initial, x)
        yield initial


def takewhile(pred, iterable):
    for x in iterable:
        if not pred(x):
            return
        yield x


def dropwhile(pred, iterable):
    it = iter(iterable)
    for x in it:
        if not pred(x):
            yield x
            break
    yield from it


def filterfalse(pred, iterable):
    for x in iterable:
        if not (pred(x) if pred else x):
            yield x


def compress(data, selectors):
    return (d for d, s in zip(data, selectors) if s)


def zip_longest(*iterables, fillvalue=None):
    its = [iter(i) for i in iterables]
    alive = len(its)
    while alive:
        row = []
        for i, it in enumerate(its):
            if it is None:
                row.append(fillvalue)
                continue
            try:
                row.append(next(it))
            except StopIteration:
                alive -= 1
                its[i] = None
                row.append(fillvalue)
        if alive:
            yield tuple(row)


def pairwise(iterable):
    it = iter(iterable)
    try:
        a = next(it)
    except StopIteration:
        return
    for b in it:
        yield a, b
        a = b


def batched(iterable, n):
    batch = []
    for x in iterable:
        batch.append(x)
        if len(batch) == n:
            yield tuple(batch)
            batch = []
    if batch:
        yield tuple(batch)


def groupby(iterable, key=None):
    group = []
    for x in iterable:
        k = x if key is None else key(x)
        if group and k != current:
            yield current, iter(group)
            group = []
        current = k
        group.append(x)
    if group:
        yield current, iter(group)


def product(*iterables, repeat=1):
    pools = [tuple(p) for p in iterables] * repeat
    if any(not p for p in pools):
        return
    index = [0] * len(pools)
    while True:
        yield tuple(p[i] for p, i in zip(pools, index))
        for pos in range(len(pools) - 1, -1, -1):
            index[pos] += 1
            if index[pos] < len(pools[pos]):
                break
            index[pos] = 0
        else:
            return


def permutations(iterable, r=None):
    pool = tuple(iterable)
    r = len(pool) if r is None else r

    def pick(taken):
        if len(taken) == r:
            yield tuple(pool[i] for i in taken)
            return
        for i in range(len(pool)):
            if i not in taken:
                yield from pick(taken + [i])

    return pick([])


def _combine(pool, r, start, again):
    if r == 0:
        yield ()
        return
    for i in range(start, len(pool)):
        for rest in _combine(pool, r - 1, i if again else i + 1, again):
            yield (pool[i],) + rest


def combinations(iterable, r):
    return _combine(tuple(iterable), r, 0, False)


def combinations_with_replacement(iterable, r):
    return _combine(tuple(iterable), r, 0, True)
