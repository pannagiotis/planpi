# Python in Plan Π

Plan Π runs [MicroPython](https://micropython.org) 1.29, changed to behave more
like CPython, the usual Python. Most ordinary programs that need only the
standard language and the modules below run unchanged. It isn't all of
CPython. To programs it says that it is Python 3.10. Libraries from PyPI can be
installed with [pip](#libraries-from-pypi-pip), if they have no parts in C.

## What works

Classes with multiple inheritance, properties and descriptors, exceptions with
causes, generators, `async`/`await`, comprehensions, `with`, f-strings,
`match`, `:=`, decorators, closures, big integers, 64-bit floats, complex
numbers, Unicode strings, `*args` and `**kwargs`, `exec` and `eval`.

Modules: `abc argparse array asyncio atexit base64 binascii bisect calendar cmd codecs collections
colorsys configparser contextlib contextvars copy csv dataclasses datetime decimal difflib enum errno
fnmatch fractions functools gc getpass gettext glob graphlib gzip hashlib heapq hmac html html.parser
http.client importlib inspect io ipaddress itertools json keyword linecache locale logging math
mimetypes numbers operator optparse os pathlib pickle pkgutil platform pprint queue quopri random re reprlib
sched secrets select shlex shutil socket ssl stat statistics string struct subprocess sys tempfile
textwrap time tomllib traceback types typing unicodedata unittest urllib uuid warnings weakref
xml.etree zipfile zlib`. Some have only the commonly used part of CPython's; of `ast` there is
only `literal_eval`, and `threading` has locks but can't start a thread.

Files are used as anywhere: `open()`, `os.listdir()`, `os.mkdir()`,
`pathlib.Path`. Modules are found next to the program, in `/lib` and in `/home/python`, in this order.

## Libraries from PyPI: pip

    pip install tabulate            # and what it needs; also: pip install 'idna>=3,<4'
    pip list                        # also: pip show tabulate
    pip remove tabulate

The libraries go into `/home/python`, where every program finds them. Exceptions are the programs in `/bin`,
`/apps` and `/lib` and those run with `sudo`: any program can change what is in `/home`, and
these must not depend on it.

- Only libraries written in Python work. pip refuses the others; with `-c` it installs one without its parts in C, as
  some also work like that.
- pip chooses versions for Python 3.10. After installing, it looks at the files, without running them,
  and says what may not work: modules that Plan Π doesn't have, metaclasses, words its Python can't read. It can't see everything.
- It never runs programs of a library, so libraries that must be built by one can't be installed.
- Everything is checked against the checksums of the index before anything is changed. This shows that a file
  arrived as it is on PyPI, not that its author means well: **a library may do all that the program using it may do**.
  A [space](README.md#spaces) or a file in `/limits` restricts that.
- pip itself is a [limited program](README.md#limits-for-programs): it reaches public addresses, writes only in
  `/home/python`, and reads besides that only `/lib` and `/home/downloads`, from where it installs a `.whl` file.

Tried, with a small example each, and they work: `attrs cachetools certifi charset-normalizer colorama emoji humanize idna markdown
mistune more-itertools packaging ply prettytable pycparser pyfiglet python-slugify qrcode rich schedule simplejson six
sortedcontainers tabulate termcolor texttable toml tomli wcwidth`. Known not to work:

| | |
|---|---|
| `click peewee beautifulsoup4 python-dateutil pyparsing` | metaclasses, or other things that Plan Π's Python doesn't have |
| `requests urllib3` | the module `email`; use `urllib.request` |
| `docutils parse` | the `locals()` of a function |
| `numpy pyyaml jinja2` | they, or what they need, are written in C |
| `networkx mpmath tinydb xmltodict num2words pygments` | something smaller each; `pygments` loads, but no more |
| `sympy` | too large |

## Network

    from urllib.request import urlopen
    print(urlopen("https://www.python.org").read().decode())

`socket` has TCP and UDP over IPv4, also for servers, and works with `select` and `asyncio`.
`ssl` has the client's side of TLS 1.2 and 1.3; it checks certificates with
`/lib/certificates.pem`. The error when a program's [limits](README.md#limits-for-programs)
forbid something is `PermissionError`.

## The `planpi` module

Windows, and functions for files that change, are in [WINDOWS.md](WINDOWS.md).

| | |
|---|---|
| `key()` | waits for a key and returns its number: a character code, or one of the constants below |
| `key_ready()` | whether a key is waiting |
| `raw(on)` | whether Ctrl-C is an ordinary key, already before the first `key()` |
| `graphics()` | whether the desktop is on the screen, so that windows can be seen |
| `move(x, y)`, `clear()` | move the cursor, clear the screen; `WIDTH`, `HEIGHT` give its size |
| `color(text, background)` | colors for what is printed next; without arguments, the normal ones |
| `sync()` | waits until all files are on the disk; `False` if they can't be saved. `os.sync()` does it too |
| `snapshot()` | [keeps how all files are now](README.md#snapshots), and returns the folder where that is |
| `run(path, *args)` | runs a program and returns its exit status |
| `spawn(path, *args)` | starts a program in the background and returns its number |
| `spawn(path, *args, admin=True)`, `run(..., admin=True)` | with [all rights](README.md#home-and-the-administrator): the user is asked for the password; `PermissionError` if not given. `admin=False`: without them, from a program that has them |
| `admin()` | whether this program has all rights |
| `new_password()` | lets the user choose another password; the program doesn't get to know it |
| `run(..., space="work")`, `spawn(..., space="work")` | in a [space](README.md#spaces), a file in `/home/spaces` |
| `space()`, `real(path)` | the space that this program is in, or `None`; what a file is called outside of it |
| `wait(pid)`, `running(pid)`, `kill(pid)`, `getpid()` | |
| `tasks()` | list of (number, name, state, CPU seconds) |
| `layout()`, `layout(name)`, `layouts()` | the keyboard layout in use; choose one; those there are |

`key()` gives Unicode characters, so `chr(k)` is the text if `32 <= k < SPECIAL`.

In a pipe, `sys.stdin` and `sys.stdout` (and their `.buffer`, for bytes) are the pipe,
and `isatty()` is `False`. Error messages still go to the console.

Keys: `UP DOWN LEFT RIGHT HOME END PAGE_UP PAGE_DOWN DELETE INSERT`, to which
`SHIFT` and `CTRL` are added when held. After `key()` has been used, Ctrl-C is
an ordinary key, until the next `input()`.

Colors: `BLACK BLUE DARK_GREEN DARK_CYAN DARK_RED PURPLE BROWN GREY DARK_GREY
LIGHT_BLUE GREEN CYAN RED PINK YELLOW WHITE`.

## Differences from CPython

These give an error:

- `except*` and exception groups, `type X = ...`, generic functions and classes
  written `def f[T]()`, `async` inside comprehensions
- metaclasses (`abc`, `enum` and `metaclass=` with a function work)
- starting a thread; `multiprocessing`, `ctypes`, `mmap`; and larger modules not provided: `ast` except
  `literal_eval`, `email`, `sqlite3`, `tkinter`, `http.server`, `xml.sax`
- `function.__code__`

These are silently different:

- `__getattribute__` and `__slots__` have no effect, and the `/` in a function's
  arguments isn't enforced
- `__del__` of classes written in Python is never called; use `with`
- annotations of functions aren't kept (those of classes are)
- `locals()` returns the global names
- a `bytearray` may change size while a `memoryview` of it exists; the view
  then keeps the old contents
- text files don't translate `\r\n`; text is always UTF-8
- for rare scripts, `str.upper()`, `isalpha()` and the like are approximate
- the clock's local time counts as UTC
- `random` starts from the clock: use `secrets` or `os.urandom` for passwords and keys
- some error messages have other words

## Limits

| | |
|---|---|
| memory of one program | 48 MiB, or an eighth of the RAM if that is more. After a `MemoryError`, large objects that are no longer used are now and then kept a little longer |
| recursion | about 1000 calls, not adjustable |
| connections of one program | 16; 48 for all |
| all files together | [the disk](README.md#disk); without one, a quarter of the computer's RAM |
| a file name; a whole path; a file | 255 bytes (127 Greek letters); 1023 bytes; 2 GB |
