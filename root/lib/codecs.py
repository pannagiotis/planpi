"""Encodings: those that Plan Π's Python has, and rot13."""
import builtins
import io

BOM_UTF8 = b"\xef\xbb\xbf"
BOM_UTF16_LE = BOM_LE = b"\xff\xfe"
BOM_UTF16_BE = BOM_BE = b"\xfe\xff"
BOM_UTF16 = BOM = BOM_LE
BOM_UTF32_LE = BOM_UTF32 = b"\xff\xfe\0\0"
BOM_UTF32_BE = b"\0\0\xfe\xff"

_errors = {}
_searches = []
_names = {"utf8": "utf-8", "u8": "utf-8", "cp65001": "utf-8", "us-ascii": "ascii", "646": "ascii", "latin": "latin-1", "latin1": "latin-1", "iso-8859-1": "latin-1",
          "iso8859-1": "latin-1", "l1": "latin-1", "utf16": "utf-16", "utf-16le": "utf-16-le", "utf-16be": "utf-16-be", "utf32": "utf-32", "rot-13": "rot13"}
_bom = {"utf-8-sig": "utf-8"}


def _name(encoding):
    if not isinstance(encoding, str):
        raise TypeError("lookup() argument must be str, not " + type(encoding).__name__)
    name = encoding.lower().replace("_", "-").replace(" ", "-")
    return _names.get(name, name)


class CodecInfo(tuple):
    def __new__(cls, encode, decode, streamreader=None, streamwriter=None, incrementalencoder=None, incrementaldecoder=None, name=None):
        return tuple.__new__(cls, (encode, decode, streamreader, streamwriter))

    def __init__(self, encode, decode, streamreader=None, streamwriter=None, incrementalencoder=None, incrementaldecoder=None, name=None):
        self.name, self.encode, self.decode = name, encode, decode
        self.streamreader, self.streamwriter = streamreader, streamwriter
        self.incrementalencoder, self.incrementaldecoder = incrementalencoder, incrementaldecoder


def _rot13(text, errors="strict"):
    out = []
    for c in text:
        a = ord(c) | 32
        out.append(chr((a - 97 + 13) % 26 + 97 - (32 - (ord(c) & 32))) if 97 <= a <= 122 and ord(c) < 128 else c)
    return "".join(out), len(text)


def _punycode():
    from encodings.punycode import punycode_decode, punycode_encode
    return CodecInfo(lambda text, errors="strict": (punycode_encode(text), len(text)), lambda data, errors="strict": (punycode_decode(data, errors), len(data)), name="punycode")


def _encode_other(text, encoding, errors):
    """For text.encode(), if Python itself doesn't have the encoding."""
    out = _other(encoding).encode(text, errors)[0]
    if not isinstance(out, bytes):
        raise TypeError("encoder returned %s instead of bytes; use codecs.encode()" % type(out).__name__)
    return out


def _decode_other(data, encoding, errors):
    out = _other(encoding).decode(data, errors)[0]
    if not isinstance(out, str):
        raise TypeError("decoder returned %s instead of str; use codecs.decode()" % type(out).__name__)
    return out


def _other(encoding):
    name = _name(encoding)
    for search in _searches:
        found = search(name.replace("-", "_"))
        if found:
            return found
    if name == "punycode":
        return _punycode()
    raise LookupError("unknown encoding: " + encoding)


def lookup(encoding):
    name = _name(encoding)
    for search in _searches:
        found = search(name.replace("-", "_"))
        if found:
            return found
    if name == "punycode":
        return _punycode()
    if name == "rot13":
        return CodecInfo(_rot13, _rot13, name=name)
    signed = name == "utf-8-sig"
    try:
        "".encode("utf-8" if signed else name)
        b"".decode("utf-8" if signed else name)
    except (LookupError, ValueError, NotImplementedError):
        raise LookupError("unknown encoding: " + encoding)

    def enc(text, errors="strict"):
        return (BOM_UTF8 + text.encode() if signed else text.encode(name, errors)), len(text)

    def dec(data, errors="strict"):
        data = bytes(data)
        if signed:
            return (data[3:] if data[:3] == BOM_UTF8 else data).decode("utf-8", errors), len(data)
        return data.decode(name, errors), len(data)

    class Encoder(IncrementalEncoder):
        def encode(self, text, final=False):
            return enc(text, self.errors)[0]

    class Decoder(IncrementalDecoder):
        _convert = staticmethod(dec)

        def _split(self, data, final):
            if final:
                return len(data)
            if name in ("utf-8", "utf-8-sig"):
                for back in range(1, min(4, len(data)) + 1):        # the start of a character
                    b = data[-back]
                    if b & 0xc0 == 0xc0:
                        return len(data) - back if back < (2 if b < 0xe0 else 3 if b < 0xf0 else 4) else len(data)
                    if b < 0x80:
                        break
            return len(data)

    class Reader(StreamReader):
        decode = staticmethod(dec)

    class Writer(StreamWriter):
        encode = staticmethod(enc)

    return CodecInfo(enc, dec, Reader, Writer, Encoder, Decoder, name={"latin-1": "iso8859-1"}.get(name, name))


def register(search):
    _searches.append(search)


def unregister(search):
    _searches.remove(search)


def encode(obj, encoding="utf-8", errors="strict"):
    return lookup(encoding).encode(obj, errors)[0]


def decode(obj, encoding="utf-8", errors="strict"):
    return lookup(encoding).decode(obj, errors)[0]


def getencoder(encoding):
    return lookup(encoding).encode


def getdecoder(encoding):
    return lookup(encoding).decode


def getreader(encoding):
    return lookup(encoding).streamreader


def getwriter(encoding):
    return lookup(encoding).streamwriter


def getincrementalencoder(encoding):
    return lookup(encoding).incrementalencoder


def getincrementaldecoder(encoding):
    return lookup(encoding).incrementaldecoder


def utf_8_decode(data, errors="strict", final=False):
    return bytes(data).decode("utf-8", errors), len(data)


def utf_8_encode(text, errors="strict"):
    return text.encode("utf-8", errors), len(text)


def register_error(name, handler):
    """Kept for lookup_error(); Plan Π's encode() and decode() don't ask it."""
    _errors[name] = handler


def lookup_error(name):
    if name in _errors:
        return _errors[name]
    raise LookupError("unknown error handler name %r" % name)


def _handler(replace):
    def handler(e):
        if replace is None:
            raise e
        return replace, e.end
    return handler


strict_errors = _errors["strict"] = _handler(None)
ignore_errors = _errors["ignore"] = _handler("")
replace_errors = _errors["replace"] = _handler("\ufffd")


class Codec:
    pass


class IncrementalEncoder:
    def __init__(self, errors="strict"):
        self.errors = errors

    def reset(self):
        pass


class IncrementalDecoder:
    def __init__(self, errors="strict"):
        self.errors = errors
        self.buffer = b""

    def reset(self):
        self.buffer = b""

    def decode(self, data, final=False):
        data = self.buffer + bytes(data)
        n = self._split(data, final)
        self.buffer = data[n:]
        return self._convert(data[:n], self.errors)[0]


BufferedIncrementalDecoder = IncrementalDecoder


class StreamWriter:
    def __init__(self, stream, errors="strict"):
        self.stream, self.errors = stream, errors

    def write(self, text):
        self.stream.write(self.encode(text, self.errors)[0])

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stream.close()


class StreamReader:
    """Reads everything at the first use."""

    def __init__(self, stream, errors="strict"):
        self.stream, self.errors, self._text = stream, errors, None

    def _all(self):
        if self._text is None:
            self._text = io.StringIO(self.decode(self.stream.read(), self.errors)[0])
        return self._text

    def read(self, size=-1, chars=-1):
        return self._all().read(size)

    def readline(self, size=None):
        return self._all().readline()

    def readlines(self):
        return list(self._all())

    def __iter__(self):
        return iter(self._all())

    def __getattr__(self, name):
        return getattr(self.stream, name)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stream.close()


class StreamReaderWriter(StreamReader):
    def __init__(self, stream, reader, writer, errors="strict"):
        super().__init__(stream, errors)
        self._writer = writer(stream, errors)
        self.decode = reader.decode
        self.write, self.writelines = self._writer.write, self._writer.writelines


def open(name, mode="r", encoding=None, errors="strict", buffering=-1):
    if encoding is None:
        return builtins.open(name, mode)
    info = lookup(encoding)
    f = builtins.open(name, mode if "b" in mode else mode + "b")
    return (info.streamreader if mode.startswith("r") and "+" not in mode else info.streamwriter)(f, errors)


def iterencode(it, encoding, errors="strict"):
    for text in it:
        yield encode(text, encoding, errors)


def iterdecode(it, encoding, errors="strict"):
    decoder = getincrementaldecoder(encoding)(errors)
    for data in it:
        text = decoder.decode(data)
        if text:
            yield text
    text = decoder.decode(b"", True)
    if text:
        yield text
