"""Tables in text files with commas."""
QUOTE_MINIMAL, QUOTE_ALL, QUOTE_NONNUMERIC, QUOTE_NONE = 0, 1, 2, 3


class Error(Exception):
    pass


class Dialect:
    delimiter = ","
    quotechar = '"'
    doublequote = True
    escapechar = None
    lineterminator = "\r\n"
    quoting = QUOTE_MINIMAL
    skipinitialspace = False
    strict = False


class excel(Dialect):
    pass


class excel_tab(excel):
    delimiter = "\t"


class unix_dialect(Dialect):
    quoting = QUOTE_ALL
    lineterminator = "\n"


_dialects = {"excel": excel, "excel-tab": excel_tab, "unix": unix_dialect}


def register_dialect(name, dialect=excel, **options):
    _dialects[name] = _options(dialect, options)


def get_dialect(name):
    try:
        return _dialects[name]
    except KeyError:
        raise Error("unknown dialect") from None


def list_dialects():
    return list(_dialects)


def _options(dialect, options):
    if isinstance(dialect, str):
        dialect = get_dialect(dialect)
    d = Dialect()
    for name in ("delimiter", "quotechar", "doublequote", "escapechar", "lineterminator", "quoting", "skipinitialspace", "strict"):
        setattr(d, name, options.pop(name) if name in options else getattr(dialect, name))
    if options:
        raise TypeError("%r is an invalid keyword argument for this function" % list(options)[0])
    if not isinstance(d.delimiter, str) or len(d.delimiter) != 1:
        raise TypeError('"delimiter" must be a 1-character string')
    return d


class reader:
    def __init__(self, lines, dialect="excel", **options):
        self.dialect = _options(dialect, options)
        self._lines = iter(lines)
        self.line_num = 0

    def __iter__(self):
        return self

    def __next__(self):
        d = self.dialect
        quote = d.quotechar if d.quoting != QUOTE_NONE else None
        row = []
        field = []
        quoted = inside = False
        started = False
        while True:
            try:
                line = next(self._lines)
            except StopIteration:
                if inside:
                    if d.strict:
                        raise Error("unexpected end of data") from None
                    break
                raise
            self.line_num += 1
            n = len(line)
            i = 0
            simple = not inside and (quote is None or quote not in line) and d.escapechar is None and not d.skipinitialspace
            if simple:
                line = line.rstrip("\r\n")
                if not line:
                    return []
                row = line.split(d.delimiter)
                if d.quoting == QUOTE_NONNUMERIC:
                    row = [float(x) for x in row]
                return row
            while i < n:
                c = line[i]
                i += 1
                if d.escapechar and c == d.escapechar and i < n:
                    field.append(line[i])
                    i += 1
                    started = True
                elif inside:
                    if c == quote:
                        if d.doublequote and i < n and line[i] == quote:
                            field.append(quote)
                            i += 1
                        else:
                            inside = False
                    else:
                        field.append(c)
                elif c == quote and not field and not quoted:
                    inside = quoted = started = True
                elif c == d.delimiter:
                    row.append(self._value(field, quoted))
                    field = []
                    quoted = False
                    started = True
                elif c in "\r\n":
                    break
                elif c == " " and d.skipinitialspace and not field and not quoted:
                    started = True
                else:
                    field.append(c)
                    started = True
            if not inside:
                break
        if started:
            row.append(self._value(field, quoted))
        return row

    def _value(self, field, quoted):
        text = "".join(field)
        return float(text) if self.dialect.quoting == QUOTE_NONNUMERIC and not quoted else text


class writer:
    def __init__(self, file, dialect="excel", **options):
        self.dialect = _options(dialect, options)
        self._write = file.write

    def writerow(self, row):
        d = self.dialect
        out = []
        for x in row:
            text = "" if x is None else x if isinstance(x, str) else repr(x) if isinstance(x, float) else str(x)
            special = any([c in text for c in (d.delimiter, d.quotechar or "\n", "\n", "\r")])
            if d.quoting == QUOTE_NONE:
                if special:
                    if not d.escapechar:
                        raise Error("need to escape, but no escapechar set")
                    text = "".join([d.escapechar + c if c in (d.delimiter, d.quotechar, d.escapechar, "\n", "\r") else c for c in text])
            elif d.quoting == QUOTE_ALL or special or (d.quoting == QUOTE_NONNUMERIC and not isinstance(x, (int, float))):
                q = d.quotechar
                text = q + (text.replace(q, q + q) if d.doublequote else text.replace(q, (d.escapechar or "") + q)) + q
            out.append(text)
        if len(out) == 1 and not out[0]:
            out[0] = d.quotechar * 2
        return self._write(d.delimiter.join(out) + d.lineterminator)

    def writerows(self, rows):
        for row in rows:
            self.writerow(row)


class DictReader:
    def __init__(self, f, fieldnames=None, restkey=None, restval=None, dialect="excel", **options):
        self._names = fieldnames
        self.restkey = restkey
        self.restval = restval
        self.reader = reader(f, dialect, **options)

    @property
    def line_num(self):
        return self.reader.line_num

    @property
    def fieldnames(self):
        if self._names is None:
            try:
                self._names = next(self.reader)
            except StopIteration:
                pass
        return self._names

    def __iter__(self):
        return self

    def __next__(self):
        names = self.fieldnames
        row = next(self.reader)
        while not row:
            row = next(self.reader)
        d = dict(zip(names, row))
        if len(row) > len(names):
            d[self.restkey] = row[len(names):]
        for n in names[len(row):]:
            d[n] = self.restval
        return d


class DictWriter:
    def __init__(self, f, fieldnames, restval="", extrasaction="raise", dialect="excel", **options):
        self.fieldnames = fieldnames
        self.restval = restval
        self.extrasaction = extrasaction
        self.writer = writer(f, dialect, **options)

    def writeheader(self):
        return self.writer.writerow(self.fieldnames)

    def writerow(self, row):
        if self.extrasaction == "raise":
            wrong = [k for k in row if k not in self.fieldnames]
            if wrong:
                raise ValueError("dict contains fields not in fieldnames: " + ", ".join([repr(x) for x in wrong]))
        return self.writer.writerow([row.get(n, self.restval) for n in self.fieldnames])

    def writerows(self, rows):
        for row in rows:
            self.writerow(row)
