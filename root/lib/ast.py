"""Only literal_eval(). (Plan Π's Python doesn't show how a program is put together.)"""
import re

_TOKEN = re.compile(r"""\s*(?:(?P<text>(?:[bBuUrR]{0,2})(?:'''(?:[^\\]|\\.)*?'''|\"\"\"(?:[^\\]|\\.)*?\"\"\"|'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*"))"""
                    r"""|(?P<number>0[xXoObB][0-9a-fA-F_]+|(?:\d[\d_]*\.?[\d_]*|\.\d[\d_]*)(?:[eE][+-]?\d+)?[jJ]?)|(?P<name>[A-Za-z_]\w*)|(?P<sign>[-+()\[\]{},:]))""", re.S)
_NAMES = {"None": None, "True": True, "False": False, "Ellipsis": ...}


class _Reader:
    def __init__(self, text):
        self.words, at, end = [], 0, len(text.rstrip())
        while at < end:
            m = _TOKEN.match(text, at)
            if not m:
                raise SyntaxError("invalid syntax")
            for kind in ("text", "number", "name", "sign"):
                if m.group(kind) is not None:
                    self.words.append((kind, m.group(kind)))
            at = m.end()
        self.words.append(("end", ""))
        self.at = 0

    def next(self):
        self.at += 1
        return self.words[self.at - 1]

    def see(self, sign):
        if self.words[self.at] == ("sign", sign):
            self.at += 1
            return True
        return False

    def need(self, sign):
        if not self.see(sign):
            raise SyntaxError("invalid syntax")

    def items(self, end):
        out, comma = [], True
        while not self.see(end) if end else self.words[self.at][0] != "end":
            if not comma:
                raise SyntaxError("invalid syntax")
            out.append(self.value())
            comma = self.see(",")
        return out, comma

    def value(self):
        left = self.one()
        while self.words[self.at] in (("sign", "+"), ("sign", "-")):        # 1+2j
            minus = self.next()[1] == "-"
            right = self.one()
            if not isinstance(right, complex) or not isinstance(left, (int, float)) or isinstance(left, bool):
                raise ValueError("malformed node or string")
            left = left - right if minus else left + right
        return left

    def one(self):
        kind, word = self.next()
        if kind == "text":
            value = eval(word)
            while self.words[self.at][0] == "text":
                value += eval(self.next()[1])
            return value
        if kind == "number":
            return eval(word)
        if kind == "name":
            if word in _NAMES:
                return _NAMES[word]
            if word == "set" and self.see("("):
                self.need(")")
                return set()
        elif word in ("-", "+") and kind == "sign":
            value = self.one()
            if isinstance(value, (int, float, complex)) and not isinstance(value, bool):
                return -value if word == "-" else value
        elif word == "[":
            return self.items("]")[0]
        elif word == "(":
            out, comma = self.items(")")
            return out[0] if len(out) == 1 and not comma else tuple(out)
        elif word == "{":
            if self.see("}"):
                return {}
            first = self.value()
            if not self.see(":"):
                rest = self.items("}")[0] if self.see(",") else self.need("}") or []
                return set([first] + rest)
            out = {first: self.value()}
            while self.see(","):
                if self.see("}"):
                    return out
                key = self.value()
                self.need(":")
                out[key] = self.value()
            self.need("}")
            return out
        raise ValueError("malformed node or string") if kind == "name" else SyntaxError("invalid syntax")


def literal_eval(text):
    """The value of a text with numbers, strings, lists and the like, and nothing that could do something."""
    if not isinstance(text, str):
        raise ValueError("malformed node or string")
    r = _Reader(text.strip(" \t"))
    value = r.value()
    if r.words[r.at] == ("sign", ","):              # 1, 2
        r.next()
        rest = r.items(None)[0] if r.words[r.at][0] != "end" else []
        value = (value,) + tuple(rest)
    if r.words[r.at][0] != "end":
        raise SyntaxError("invalid syntax")
    return value
