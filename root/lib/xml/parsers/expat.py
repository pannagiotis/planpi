"""Reads XML, with the part of the real expat's functions that ElementTree uses. It takes the whole text at
the end, not in pieces. Definitions in a DOCTYPE are skipped, so a small file can't grow large through them,
and nothing outside of the text is ever read."""
import re

version_info = (2, 6, 0)
XML_ERROR_UNDEFINED_ENTITY = 11
_NAME = r"[^\s<>/=&;!?\"'\[\]]+"
_TAG = re.compile(r"<(" + _NAME + r")((?:\s+" + _NAME + r"\s*=\s*(?:\"[^\"<]*\"|'[^'<]*'))*)\s*(/?)>")
_ATTRIBUTE = re.compile(r"\s+(" + _NAME + r")\s*=\s*(?:\"([^\"<]*)\"|'([^'<]*)')")
_END = re.compile(r"</(" + _NAME + r")\s*>")
_REFERENCE = re.compile(r"&(#x[0-9a-fA-F]+|#\d+|" + _NAME + r");|&")
_ENTITIES = {"lt": "<", "gt": ">", "amp": "&", "quot": '"', "apos": "'"}
_XML = "http://www.w3.org/XML/1998/namespace"


class ExpatError(Exception):
    pass


error = ExpatError


class errors:
    XML_ERROR_SYNTAX = "syntax error"


class _Parser:
    def __init__(self, encoding, separator):
        self._encoding, self._separator, self._pieces = encoding, separator, []
        self._text, self._at = "", 0
        for kind in ("StartElement", "EndElement", "CharacterData", "Comment", "ProcessingInstruction", "StartNamespaceDecl", "EndNamespaceDecl", "Default", "StartCdataSection",
                     "EndCdataSection", "StartDoctypeDecl", "EndDoctypeDecl", "XmlDecl"):
            setattr(self, kind + "Handler", None)
        self.DefaultHandlerExpand = None
        self.ordered_attributes = self.buffer_text = False

    @property
    def ErrorLineNumber(self):
        return self._text.count("\n", 0, self._at) + 1

    CurrentLineNumber = ErrorLineNumber

    @property
    def ErrorColumnNumber(self):
        return self._at - (self._text.rfind("\n", 0, self._at) + 1)

    CurrentColumnNumber = ErrorColumnNumber

    def GetReparseDeferralEnabled(self):
        return False

    def SetReparseDeferralEnabled(self, on):
        pass

    def _fail(self, message, code=4):
        e = ExpatError("%s: line %d, column %d" % (message, self.ErrorLineNumber, self.ErrorColumnNumber))
        e.code, e.lineno, e.offset = code, self.ErrorLineNumber, self.ErrorColumnNumber
        raise e

    def ParseFile(self, f):
        return self.Parse(f.read(), True)

    def Parse(self, data, final=False):
        if data:
            self._pieces.append(data)
        if final:
            self._run()
        return 1

    def _decode(self):
        if not self._pieces:
            return ""
        if isinstance(self._pieces[0], str):
            return "".join(self._pieces)
        data = b"".join(self._pieces)
        name = self._encoding
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
            name = "utf-16"
        elif name is None:
            m = re.match(rb"\s*<\?xml[^>]*encoding\s*=\s*[\"']([\w.-]+)", data)
            name = m.group(1).decode() if m else "utf-8"
        try:
            text = data.decode(name)
        except LookupError:
            self._fail("unknown encoding", 18)
        except UnicodeError:
            self._fail("not well-formed (invalid token)")
        return text[1:] if text[:1] == "\ufeff" else text

    def _expand(self, text):
        if "&" not in text:
            return text

        def value(m):
            name = m.group(1)
            if name is None:
                self._fail("not well-formed (invalid token)")
            if name[0] == "#":
                code = int(name[2:], 16) if name[1] in "xX" else int(name[1:])
                if not 0 < code < 0x110000 or 0xd800 <= code < 0xe000:
                    self._fail("reference to invalid character number", 14)
                return chr(code)
            if name not in _ENTITIES:
                self._fail("undefined entity &%s;" % name, XML_ERROR_UNDEFINED_ENTITY)
            return _ENTITIES[name]
        return _REFERENCE.sub(value, text)

    def _full(self, name, spaces, attribute=False):
        """The name with the address of its namespace"""
        first, colon, rest = name.partition(":")
        if not colon:
            first, rest = "", name
            if attribute:
                return name
        for known in reversed(spaces):
            if first in known:
                return known[first] + self._separator + rest if known[first] else rest
        if colon:
            self._fail("unbound prefix", 27)
        return name

    def _data(self, text):
        if text:
            if self.CharacterDataHandler:
                self.CharacterDataHandler(text)
            elif self.DefaultHandlerExpand:
                self.DefaultHandlerExpand(text)

    def _run(self):
        text = self._text = self._decode().replace("\r\n", "\n").replace("\r", "\n")
        self._pieces = []
        at, end, is_open, spaces, seen = 0, len(text), [], [{"xml": _XML}], False
        while at < end:
            self._at = at
            if text[at] != "<":
                stop = text.find("<", at)
                stop = end if stop < 0 else stop
                piece = text[at:stop]
                if is_open:
                    if "]]>" in piece:
                        self._fail("not well-formed (invalid token)")
                    self._data(self._expand(piece))
                elif piece.strip():
                    self._fail("junk after document element" if seen else "syntax error", 9 if seen else 2)
                at = stop
                continue
            if text.startswith("</", at):
                m = _END.match(text, at)
                if not m:
                    self._fail("not well-formed (invalid token)")
                if not is_open or is_open[-1] != m.group(1):
                    self._fail("mismatched tag", 7)
                is_open.pop()
                self._close(m.group(1), spaces)
            elif text.startswith("<!--", at):
                stop = text.find("--", at + 4)
                if stop < 0 or text[stop:stop + 3] != "-->":
                    self._fail("not well-formed (invalid token)")
                if self.CommentHandler:
                    self.CommentHandler(text[at + 4:stop])
                at = stop + 3
                continue
            elif text.startswith("<![CDATA[", at):
                stop = text.find("]]>", at)
                if stop < 0 or not is_open:
                    self._fail("unclosed CDATA section" if is_open else "syntax error", 20)
                self._data(text[at + 9:stop])
                at = stop + 3
                continue
            elif text.startswith("<?", at):
                stop = text.find("?>", at)
                if stop < 0:
                    self._fail("unclosed token", 5)
                target, _, rest = text[at + 2:stop].partition(" ")
                if target.strip().lower() == "xml":
                    if at:
                        self._fail("XML or text declaration not at start of entity", 30)
                elif self.ProcessingInstructionHandler:
                    self.ProcessingInstructionHandler(target, rest.strip())
                at = stop + 2
                continue
            elif text.startswith("<!DOCTYPE", at):
                if seen:
                    self._fail("syntax error", 2)
                at = self._doctype(text, at, end)
                continue
            else:
                m = _TAG.match(text, at)
                if not m:
                    self._fail("unclosed token" if text.find(">", at) < 0 else "not well-formed (invalid token)")
                if seen and not is_open:
                    self._fail("junk after document element", 9)
                seen = True
                self._open(m.group(1), m.group(2), spaces)
                if m.group(3):
                    self._close(m.group(1), spaces)
                else:
                    is_open.append(m.group(1))
            at = m.end()
        self._at = end
        if is_open or not seen:
            self._fail("no element found", 3)

    def _doctype(self, text, at, end):
        depth = 0
        while at < end:
            c = text[at]
            if c in "\"'":
                at = text.find(c, at + 1)
                if at < 0:
                    break
            elif text.startswith("<!--", at):
                at = text.find("-->", at)
                if at < 0:
                    break
            elif c in "<[":
                depth += 1
            elif c in ">]":
                depth -= 1
                if not depth:
                    return at + 1
            at += 1
        self._fail("unclosed token", 5)

    def _open(self, name, rest, spaces):
        pairs, names, new = [], set(), {}
        for m in _ATTRIBUTE.finditer(rest):
            key, a, b = m.groups()
            if key in names:
                self._fail("duplicate attribute", 8)
            names.add(key)
            value = self._expand((b if a is None else a).replace("\n", " ").replace("\t", " "))
            if key == "xmlns" or key.startswith("xmlns:"):
                new[key[6:]] = value
                if self.StartNamespaceDeclHandler:
                    self.StartNamespaceDeclHandler(key[6:] or None, value)
            else:
                pairs.append((key, value))
        spaces.append(new)
        out = [(self._full(k, spaces, True), v) for k, v in pairs]
        if self.StartElementHandler:
            self.StartElementHandler(self._full(name, spaces), [x for p in out for x in p] if self.ordered_attributes else dict(out))

    def _close(self, name, spaces):
        if self.EndElementHandler:
            self.EndElementHandler(self._full(name, spaces))
        for prefix in reversed(list(spaces.pop())):
            if self.EndNamespaceDeclHandler:
                self.EndNamespaceDeclHandler(prefix or None)


def ParserCreate(encoding=None, namespace_separator=None, intern=None):
    return _Parser(encoding, namespace_separator)
