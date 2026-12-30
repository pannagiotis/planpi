"""The mail protocol IMAP, as far as /bin/maild.py and /bin/facesd.py need it; always encrypted.

    server = Server("imap.example.com", 993)
    server.ask("LOGIN", b"ann", b"password")    # [[line, literal, line, ...], ...]; mailtext.py takes them apart"""
import re
import socket
import ssl

from mailtext import plain

LINE = 1 << 20                                  # more than this is no answer to what is asked


class Refused(Exception):
    """The server is there, but says no: trying again won't help."""


class Server:
    """literal: the most bytes that it may send at once inside of an answer."""

    def __init__(self, host, port, literal=1 << 16):
        self.number, self.rest, self.literal = 0, b"", literal
        s = socket.create_connection((host, port), 20)
        try:
            self.s = ssl.create_default_context().wrap_socket(s, server_hostname=host)
            if not self.answer()[0].upper().startswith((b"* OK", b"* PREAUTH")):
                raise OSError("this is no mail server")
        except BaseException:
            s.close()
            raise

    def more(self):
        data = self.s.recv(16384)
        if not data:
            raise OSError("the server has ended the connection")
        self.rest += data

    def answer(self):
        """One answer: [line, literal, line, ...]"""
        out = []
        while True:
            while b"\r\n" not in self.rest:
                if len(self.rest) > LINE:
                    raise OSError("the server says too much")
                self.more()
            line, _, self.rest = self.rest.partition(b"\r\n")
            out.append(line)
            m = re.search(rb"\{(\d{1,9})\}$", line)
            if not m:
                return out
            size = int(m[1])
            if size > self.literal or len(out) > 400:
                raise OSError("the server says too much")
            while len(self.rest) < size:
                self.more()
            out.append(self.rest[:size])
            self.rest = self.rest[size:]

    def ask(self, *words):
        """Sends a command; bytes in it go as they are, whatever is in them, also in pieces (mailtext.Long). Returns the answers."""
        self.number += 1
        tag = b"k%d" % self.number
        line, out = tag, []
        for word in words:
            if not isinstance(word, str):
                self.s.sendall(line + b" {%d}\r\n" % len(word))
                while True:
                    got = self.answer()
                    if got[0][:1] == b"+":
                        break
                    if got[0].startswith(tag + b" "):
                        raise Refused(self.reason(got[0]))
                if isinstance(word, bytes):
                    line = word
                    continue
                for piece in word:
                    self.s.sendall(piece)
                line = b""
            else:
                line += b" " + word.encode()
        self.s.sendall(line + b"\r\n")
        while True:
            got = self.answer()
            if got[0].startswith(tag + b" "):
                if got[0].split(b" ")[1].upper() != b"OK":
                    raise Refused(self.reason(got[0]))
                return out
            if got[0][:5].upper() == b"* BYE":
                raise OSError("the server has ended the connection")
            out.append(got)

    def reason(self, line):
        text = line.split(b" ", 2)[-1].decode("utf-8", "replace")
        return plain(re.sub(r"^\[[^\]]*\] *", "", text), 160)
