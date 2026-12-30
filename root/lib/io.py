from uio import *
import uio as _io

SEEK_SET = 0
SEEK_CUR = 1
SEEK_END = 2


class RawIOBase(IOBase):
    pass


class BufferedIOBase(IOBase):
    pass


class TextIOBase(IOBase):
    pass


class UnsupportedOperation(OSError, ValueError):
    pass


DEFAULT_BUFFER_SIZE = 8192


class TextIOWrapper(TextIOBase):
    """Text over a file of bytes."""

    def __init__(self, buffer, encoding="utf-8", errors="strict", newline=None, line_buffering=False, write_through=False):
        self.buffer, self.encoding, self.errors = buffer, encoding or "utf-8", errors or "strict"
        self._rest = b""

    def write(self, text):
        self.buffer.write(text.encode(self.encoding, self.errors))
        return len(text)

    def read(self, size=-1):
        import codecs
        if size is None or size < 0:
            data, self._rest = self._rest + self.buffer.read(), b""
            return codecs.decode(data, self.encoding, self.errors).replace("\r\n", "\n")
        out = ""
        decoder = codecs.getincrementaldecoder(self.encoding)(self.errors)
        while len(out) < size:
            b, self._rest = self._rest[:1] or self.buffer.read(1), self._rest[1:]
            out += decoder.decode(b, not b)
            if not b:
                break
        return out

    def readline(self, size=-1):
        while b"\n" not in self._rest:
            more = self.buffer.read(4096)
            if not more:
                break
            self._rest += more
        end = self._rest.find(b"\n") + 1 or len(self._rest)
        line, self._rest = self._rest[:end], self._rest[end:]
        return line.decode(self.encoding, self.errors).replace("\r\n", "\n")

    def __iter__(self):
        return self

    def __next__(self):
        line = self.readline()
        if not line:
            raise StopIteration
        return line

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def flush(self):
        if hasattr(self.buffer, "flush"):
            self.buffer.flush()

    def detach(self):
        return self.buffer

    def isatty(self):
        return hasattr(self.buffer, "isatty") and self.buffer.isatty()

    def close(self):
        self.buffer.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def text_encoding(encoding, stacklevel=2):
    return encoding or "utf-8"
