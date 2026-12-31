"""Highlighting for the files of web pages: HTML, CSS, JavaScript and PHP, also one inside the other. editing.py uses it.

scan(line, state, language) colors one line. The state says in what the line starts, as a tuple of what is open, the outermost
first: ("html",) then ("js", -1) then ("note", "*/") is a comment in a script in a page. "" is the start of a file."""
import re

from planpi import DARK_GREY, GREEN, CYAN, RED, PINK, YELLOW, WHITE

START = {"HTML": (("html",),), "PHP": (("html",),), "CSS": (("css", 0),), "JavaScript": (("js", -1),)}
LONGEST = 5000                                  # longer lines, as in files made small by a program, stay without colors

HTML = re.compile(r"(?P<comment><!--)|(?P<php><\?(?:php\b|=|(?!xml)))|(?P<tag></?[A-Za-z][\w:.-]*)|(?P<note><[!?][^>]*>?)|(?P<entity>&#?\w+;)")
TAG = re.compile(r"""(?P<php><\?(?:php\b|=)?)|(?P<end>/?>)|(?P<value>=\s*[^\s"'<>]+)|(?P<quote>["'])|(?P<name>[^\s"'<>/=]+)""")
LEAVES = re.compile(r"</(?:script|style)\b|<\?(?:php\b|=|(?!xml))", re.IGNORECASE)      # ends a script, whatever it is in

JS = re.compile(r"""(?P<note>/\*)|(?P<comment>//.*)|(?P<string>"(?:[^"\\]|\\.)*"?|'(?:[^'\\]|\\.)*'?)|(?P<text>`)|(?P<brace>[{}])
    |(?P<number>(?:\d|\.\d)[\w.]*)|(?P<name>(?:[^\W\d]|\$)[\w$]*)|(?P<slash>/)""", re.VERBOSE)
PATTERN = re.compile(r"/(?:[^\\/\[]|\\.|\[(?:[^\]\\]|\\.)*\])+/[a-z]*")
JS_WORDS = set("""async await break case catch class const continue debugger default delete do else export extends finally for from
    function get if import in instanceof let new of return set static switch throw try typeof var void while with yield""".split())
JS_FIXED = {"true", "false", "null", "undefined", "NaN", "Infinity", "this", "super"}
JS_KNOWN = set("""Array Boolean Date Error JSON Map Math Number Object Promise Proxy Reflect RegExp Set String Symbol WeakMap WeakSet
    console document window globalThis navigator location history localStorage sessionStorage fetch setTimeout setInterval
    clearTimeout clearInterval parseInt parseFloat isNaN require module exports""".split())

PHP = re.compile(r"""(?P<end>\?>)|(?P<note>/\*)|(?P<comment>(?:\#(?!\[)|//)(?:(?!\?>).)*)|(?P<label><<<\s*["']?\w+["']?)|(?P<quote>["'])
    |(?P<variable>\$\w+)|(?P<number>(?:\d|\.\d)[\w.]*)|(?P<name>[^\W\d]\w*)""", re.VERBOSE)
PHP_WORDS = set("""abstract and array as break callable case catch class clone const continue declare default do echo else elseif empty
    enddeclare endfor endforeach endif endswitch endwhile enum exit extends final finally fn for foreach function global goto if
    implements include include_once instanceof insteadof interface isset list match namespace new or print private protected public
    readonly require require_once return static switch throw trait try unset use var while xor yield die""".split())
PHP_FIXED = {"true", "false", "null", "self", "parent"}

CSS_NEXT = re.compile(r"""/\*|["'{};]""")
CSS_STRING = re.compile(r""""(?:[^"\\]|\\.)*"?|'(?:[^'\\]|\\.)*'?""")
CSS_BLOCK = re.compile(r"[{};]")
PROPERTY = re.compile(r"\s*[\w-]+\s*(?=:)")
SELECTOR = re.compile(r"(?P<at>@[\w-]+)|(?P<number>\d[\w.%]*)|(?P<name>[.#]?::?[\w-]+|[.#]?[A-Za-z_-][\w-]*)")
VALUE = re.compile(r"(?P<at>@[\w-]+|!\s*\w+)|(?P<number>#[0-9A-Fa-f]+|[+-]?(?:\d|\.\d)[\w.%]*)|(?P<variable>--[\w-]+)|(?P<name>[A-Za-z_-][\w-]*)")


def close(line, i, stack, spans, end, color):
    """Colors up to the end of something, which may be on another line. A backslash protects, except in comments."""
    note, j = stack[-1][0] == "note", i
    while True:
        j = line.find(end, j)
        if j < 0:
            spans.append((i, len(line), color))
            return len(line)
        slashes = 0
        while not note and j - slashes > i and line[j - slashes - 1] == "\\":
            slashes += 1
        j += len(end)
        if slashes % 2 == 0:
            stack.pop()
            spans.append((i, j, color))
            return j


def html(line, i, stack, spans):
    m = HTML.search(line, i)
    if not m:
        return len(line)
    kind, (a, b) = m.lastgroup, m.span()
    if kind == "comment":
        stack.append(("note", "-->"))
        return a
    if kind == "tag":
        stack.append(("tag", m.group()[1:].lower()))
    elif kind == "php":
        stack.append(("php",))
    spans.append((a, b, {"tag": YELLOW, "php": RED, "entity": PINK}.get(kind, DARK_GREY)))
    return b


def tag(line, i, stack, spans):
    m = TAG.search(line, i)
    if not m:
        return len(line)
    kind, (a, b) = m.lastgroup, m.span()
    if kind == "quote":
        stack.append(("value", m.group()))
        spans.append((a, b, GREEN))
    elif kind == "php":
        stack.append(("php",))
        spans.append((a, b, RED))
    elif kind == "end":
        name = stack.pop()[1]
        spans.append((a, b, YELLOW))
        if m.group() == ">" and name in ("script", "style"):
            stack.append(("js", -1) if name == "script" else ("css", 0))
    elif kind == "value":
        spans.append((a + 1, b, GREEN))
    else:
        spans.append((a, b, CYAN))
    return b


def value(line, i, stack, spans):
    """Of an attribute; PHP may be in it."""
    end, php = line.find(stack[-1][1], i), line.find("<?", i)
    if php < 0 or 0 <= end < php:
        return close(line, i, stack, spans, stack[-1][1], GREEN) if end < 0 or line[end - 1:end] != "\\" else plain_end(end + 1, i, stack, spans)
    if php > i:
        spans.append((i, php, GREEN))
    b = php + (5 if line[php:php + 5].lower() == "<?php" else 3 if line[php + 2:php + 3] == "=" else 2)
    spans.append((php, b, RED))
    stack.append(("php",))
    return b


def plain_end(b, i, stack, spans):
    stack.pop()                                 # in HTML, a backslash protects nothing
    spans.append((i, b, GREEN))
    return b


def js(line, i, stack, spans):
    after = ""                                  # the word before this one
    while m := JS.search(line, i):
        kind, text, (a, i) = m.lastgroup, m.group(), m.span()
        color = None
        if kind == "note":
            stack.append(("note", "*/"))
            return mark(spans, a, i)
        if kind == "text":
            stack.append(("text",))
            return mark(spans, a, i, GREEN)
        if kind == "brace":
            depth = stack[-1][1]
            if depth >= 0:                      # in ${ } of a text
                if text == "}" and depth == 0:
                    stack.pop()
                    return mark(spans, a, i, GREEN)
                stack[-1] = "js", depth + (1 if text == "{" else -1)
        elif kind == "slash":                   # divides, or begins a pattern
            before = line[:a].rstrip()
            if not before or before[-1] in "(,=:[!&|?{};+>" or after in ("return", "typeof", "case"):
                if p := PATTERN.match(line, a):
                    i, color = p.end(), GREEN
        elif kind != "name":
            color = {"comment": DARK_GREY, "string": GREEN, "number": PINK}[kind]
        else:
            called = line[i:i + 1] == "("
            if a and line[a - 1] == "." and line[a - 2:a] != "..":
                color = WHITE if called else None
            elif text in JS_WORDS:
                color = YELLOW
            elif text in JS_FIXED:
                color = PINK
            elif text in JS_KNOWN:
                color = CYAN
            elif called or after in ("function", "class"):
                color = WHITE
        after = text
        if color is not None:
            spans.append((a, i, color))
    return len(line)


def mark(spans, a, b, color=DARK_GREY):
    spans.append((a, b, color))
    return b


def text(line, i, stack, spans):
    """Between ` and `, where ${ } has a script again."""
    j = i
    while j < len(line):
        if line[j] == "\\":
            j += 2
        elif line[j] == "`":
            stack.pop()
            return mark(spans, i, j + 1, GREEN)
        elif line[j:j + 2] == "${":
            stack.append(("js", 0))
            return mark(spans, i, j + 2, GREEN)
        else:
            j += 1
    return mark(spans, i, len(line), GREEN)


def css(line, i, stack, spans):
    depth = stack[-1][1]
    m, block = CSS_NEXT.search(line, i), CSS_BLOCK.search(line, i)
    end = m.start() if m else len(line)
    if block.group() == "{" if block else depth == 0:
        for t in SELECTOR.finditer(line[i:end]):
            word = t.group()
            color = {"at": RED, "number": PINK}.get(t.lastgroup) or {".": WHITE, "#": PINK, ":": CYAN}.get(word[0], YELLOW)
            spans.append((i + t.start(), i + t.end(), color))
    else:
        if i == 0 or line[i - 1] in "{};/":
            if p := PROPERTY.match(line, i):
                if p.end() <= end:
                    spans.append((i, p.end(), CYAN))
                    i = p.end()
        for t in VALUE.finditer(line[i:end]):
            color = {"at": RED, "number": PINK, "variable": CYAN}.get(t.lastgroup) or (WHITE if line[i + t.end():i + t.end() + 1] == "(" else None)
            if color is not None:
                spans.append((i + t.start(), i + t.end(), color))
    if not m:
        return len(line)
    what = m.group()
    if what == "/*":
        stack.append(("note", "*/"))
        return mark(spans, end, end + 2)
    if what in "\"'":
        return mark(spans, end, CSS_STRING.match(line, end).end(), GREEN)
    if what != ";":
        stack[-1] = "css", max(depth + (1 if what == "{" else -1), 0)
    return end + 1


def php(line, i, stack, spans):
    after = ""
    while m := PHP.search(line, i):
        kind, word, (a, i) = m.lastgroup, m.group(), m.span()
        color = None
        if kind == "end":
            stack.pop()
            return mark(spans, a, i, RED)
        if kind == "note":
            stack.append(("note", "*/"))
            return mark(spans, a, i)
        if kind == "quote":
            stack.append(("string", word))
            return mark(spans, a, i, GREEN)
        if kind == "label":
            stack.append(("label", word.strip("<\"' \t")))
            return mark(spans, a, len(line), GREEN)
        if kind != "name":
            color = {"comment": DARK_GREY, "variable": CYAN, "number": PINK}[kind]
        elif line[max(a - 2, 0):a] in ("->", "::"):
            color = WHITE if line[i:i + 1] == "(" else None
        elif word.lower() in PHP_WORDS:
            color = YELLOW
        elif word.lower() in PHP_FIXED:
            color = PINK
        elif line[i:i + 1] == "(" or after in ("function", "class", "interface", "trait", "enum", "new"):
            color = WHITE
        after = word
        if color is not None:
            spans.append((a, i, color))
    return len(line)


def label(line, i, stack, spans):
    """The lines after <<<NAME, until one that begins with that name."""
    name, begin = stack[-1][1], len(line) - len(line.lstrip())
    rest = line[begin:]
    if i == 0 and rest.startswith(name) and not (rest[len(name):len(name) + 1].isalnum() or rest[len(name):len(name) + 1] == "_"):
        stack.pop()
        return mark(spans, 0, begin + len(name), GREEN)
    return mark(spans, i, len(line), GREEN)


STEPS = {"html": html, "tag": tag, "value": value, "js": js, "text": text, "css": css, "php": php, "label": label,
         "note": lambda line, i, stack, spans: close(line, i, stack, spans, stack[-1][1], DARK_GREY),
         "string": lambda line, i, stack, spans: close(line, i, stack, spans, stack[-1][1], GREEN)}


def leaves(line, i, stack):
    """Where a script or a style in a page ends, or PHP begins in it: that counts first, also in a text or comment. None: nowhere."""
    if len(stack) < 2 or stack[0][0] != "html" or stack[1][0] not in ("js", "css") or ("php",) in stack:
        return None
    return LEAVES.search(line, i)


def scan(line, state, language):
    """[(start, end, color)] and the state of the next line."""
    state = state or START[language]
    if len(line) > LONGEST:
        return [], state
    stack, spans, i = list(state), [], 0
    while i < len(line):
        m = leaves(line, i, stack)
        if not m:
            i = STEPS[stack[-1][0]](line, i, stack, spans)
        elif m.start() > i:
            i = STEPS[stack[-1][0]](line[:m.start()], i, stack, spans)
        elif line[i + 1] == "/":
            del stack[1:]
        else:
            stack.append(("php",))
            i = mark(spans, i, m.end(), RED)
    return spans, tuple(stack)


QUIET = {"html": ("<",), "js": ("/*", "`", "{", "}", "</", "<?"), "css": ("/*", "{", "}", "</", "<?"), "php": ("?>", "/*", "<<<", '"', "'")}


WHOLE = re.compile(r"""(?:[^<]|</?(?!script|style)[A-Za-z][^<>"']*(?:"[^"]*"[^<>"']*|'[^']*'[^<>"']*)*>)*$""", re.IGNORECASE)      # tags that end in this line


def after(line, state, language):
    """The state of the next line; for most lines, that is quick to say."""
    state = state or START[language]
    if state[-1][0] == "html" and "<?" not in line and len(line) < 500 and WHOLE.match(line):
        return state
    if not any(q in line for q in QUIET.get(state[-1][0], ("",))):
        return state
    return scan(line, state, language)[1]
