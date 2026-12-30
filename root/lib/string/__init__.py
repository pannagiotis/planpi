# Some strings for ctype-style character classification
whitespace = " \t\n\r\v\f"
ascii_lowercase = "abcdefghijklmnopqrstuvwxyz"
ascii_uppercase = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
ascii_letters = ascii_lowercase + ascii_uppercase
digits = "0123456789"
hexdigits = digits + "abcdef" + "ABCDEF"
octdigits = "01234567"
punctuation = """!"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"""
printable = digits + ascii_letters + punctuation + whitespace


def translate(s, map):
    import io

    sb = io.StringIO()
    for c in s:
        v = ord(c)
        if v in map:
            v = map[v]
            if isinstance(v, int):
                sb.write(chr(v))
            elif v is not None:
                sb.write(v)
        else:
            sb.write(c)
    return sb.getvalue()


def capwords(s, sep=None):
    return (sep or " ").join([w.capitalize() for w in s.split(sep)])


class Template:
    delimiter = "$"

    def __init__(self, template):
        self.template = template

    def _names(self):
        # (text before, name or None, original)
        import re
        text = self.template
        at = 0
        for m in re.finditer(r"\$(?:(\$)|([_a-zA-Z]\w*)|\{([_a-zA-Z]\w*)\}|())", text):
            yield text[at:m.start()], m, m.group()
            at = m.end()
        yield text[at:], None, ""

    def _fill(self, mapping, kw, safe):
        out = []
        for before, m, original in self._names():
            out.append(before)
            if m is None:
                break
            name = m.group(2) or m.group(3)
            if m.group(1):
                out.append("$")
            elif name is None:
                if not safe:
                    raise ValueError("Invalid placeholder in string: line %d, col %d" % (
                        self.template.count("\n", 0, m.start()) + 1, m.start() - (self.template.rfind("\n", 0, m.start()) + 1) + 1))
                out.append(original)
            elif name in kw:
                out.append(str(kw[name]))
            elif safe:
                try:
                    out.append(str(mapping[name]))
                except KeyError:
                    out.append(original)
            else:
                out.append(str(mapping[name]))
        return "".join(out)

    def substitute(self, mapping={}, /, **kw):
        return self._fill(mapping, kw, False)

    def safe_substitute(self, mapping={}, /, **kw):
        return self._fill(mapping, kw, True)

    def get_identifiers(self):
        out = []
        for _, m, _ in self._names():
            name = m and (m.group(2) or m.group(3))
            if name and name not in out:
                out.append(name)
        return out


class Formatter:
    def format(self, format_string, /, *args, **kw):
        return format_string.format(*args, **kw)

    def vformat(self, format_string, args, kw):
        return format_string.format(*args, **kw)
