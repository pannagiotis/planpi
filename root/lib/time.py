# Plan Π: the built-in time module plus struct_time and strftime.
import utime as _time
from utime import *
from collections import namedtuple as _namedtuple

timezone = 0
altzone = 0
daylight = 0
tzname = ("UTC", "UTC")

struct_time = _namedtuple("struct_time", ("tm_year", "tm_mon", "tm_mday", "tm_hour", "tm_min", "tm_sec",
                                          "tm_wday", "tm_yday", "tm_isdst"))
_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December")


def localtime(secs=None):
    return struct_time(*(_time.localtime(None if secs is None else int(secs)) + (0,)))


gmtime = localtime


def mktime(t):
    return float(_time.mktime(tuple(t)))


def strftime(fmt, t=None):
    if t is None:
        t = localtime()
    out = []
    i = 0
    while i < len(fmt):
        c = fmt[i]
        i += 1
        if c != "%" or i == len(fmt):
            out.append(c)
            continue
        c = fmt[i]
        i += 1
        if c == "Y": s = "%d" % t[0]
        elif c == "m": s = "%02d" % t[1]
        elif c == "d": s = "%02d" % t[2]
        elif c == "e": s = "%2d" % t[2]
        elif c == "H": s = "%02d" % t[3]
        elif c == "I": s = "%02d" % (t[3] % 12 or 12)
        elif c == "M": s = "%02d" % t[4]
        elif c == "S": s = "%02d" % t[5]
        elif c == "y": s = "%02d" % (t[0] % 100)
        elif c == "j": s = "%03d" % t[7]
        elif c == "p": s = "AM" if t[3] < 12 else "PM"
        elif c == "a": s = _DAYS[t[6]][:3]
        elif c == "A": s = _DAYS[t[6]]
        elif c in "bh": s = _MONTHS[t[1] - 1][:3]
        elif c == "B": s = _MONTHS[t[1] - 1]
        elif c == "w": s = str((t[6] + 1) % 7)
        elif c == "u": s = str(t[6] + 1)
        elif c in "Xs": s = strftime("%H:%M:%S", t) if c == "X" else str(int(mktime(t)))
        elif c == "T": s = strftime("%H:%M:%S", t)
        elif c == "R": s = strftime("%H:%M", t)
        elif c == "F": s = strftime("%Y-%m-%d", t)
        elif c in "xD": s = strftime("%m/%d/%y", t)
        elif c == "c": s = strftime("%a %b %e %H:%M:%S %Y", t)
        elif c == "Z": s = "UTC"
        elif c == "z": s = "+0000"
        elif c == "n": s = "\n"
        elif c == "t": s = "\t"
        elif c == "%": s = "%"
        else: s = "%" + c
        out.append(s)
    return "".join(out)


def asctime(t=None):
    return strftime("%c", t)


def ctime(secs=None):
    return asctime(localtime(secs))


def _strptime(text, fmt):
    """The nine numbers of a time, the microseconds, and the offset of the zone or None."""
    year, month, day, hour, minute, second, us, weekday, yday, offset = 1900, 1, 1, 0, 0, 0, 0, None, None, None
    pm = None
    at = 0
    bad = ValueError("time data %r does not match format %r" % (text, fmt))
    for a, b in (("%T", "%H:%M:%S"), ("%X", "%H:%M:%S"), ("%R", "%H:%M"), ("%F", "%Y-%m-%d"), ("%D", "%m/%d/%y"), ("%x", "%m/%d/%y"),
                 ("%c", "%a %b %d %H:%M:%S %Y")):
        fmt = fmt.replace(a, b)

    def number(most, low, high):
        nonlocal at
        end = at
        while end < len(text) and end - at < most and text[end].isdigit():
            end += 1
        while end > at and int(text[at:end]) > high:
            end -= 1
        if end == at or int(text[at:end]) < low:
            raise bad
        n = int(text[at:end])
        at = end
        return n

    def name(names, short):
        nonlocal at
        for i, n in enumerate(names):
            n = n[:3] if short else n
            if text[at:at + len(n)].lower() == n.lower():
                at += len(n)
                return i
        raise bad
    i = 0
    while i < len(fmt):
        c = fmt[i]
        i += 1
        if c.isspace():
            while at < len(text) and text[at].isspace():
                at += 1
            continue
        if c != "%":
            if text[at:at + 1].lower() != c.lower():
                raise bad
            at += 1
            continue
        c = fmt[i:i + 1]
        i += 1
        if c == "Y": year = number(4, 0, 9999)
        elif c == "y":
            year = number(2, 0, 99)
            year += 1900 if year > 68 else 2000
        elif c == "m": month = number(2, 1, 12)
        elif c in ("d", "e"): day = number(2, 1, 31)
        elif c == "H": hour = number(2, 0, 23)
        elif c == "I": hour = number(2, 1, 12) % 12
        elif c == "M": minute = number(2, 0, 59)
        elif c == "S": second = number(2, 0, 61)
        elif c == "j": yday = number(3, 1, 366)
        elif c == "f":
            start = at
            us = number(6, 0, 999999)
            us *= 10 ** (6 - (at - start))
        elif c == "p": pm = name(("AM", "PM"), False)
        elif c == "a": weekday = name(_DAYS, True)
        elif c == "A": weekday = name(_DAYS, False)
        elif c in ("b", "h"): month = name(_MONTHS, True) + 1
        elif c == "B": month = name(_MONTHS, False) + 1
        elif c == "Z": name(("UTC", "GMT"), False)
        elif c == "z":
            if text[at:at + 1] == "Z":
                at += 1
                offset = 0
            else:
                sign = text[at:at + 1]
                if sign not in ("+", "-"):
                    raise bad
                at += 1
                offset = number(2, 0, 23) * 3600
                if text[at:at + 1] == ":":
                    at += 1
                offset += number(2, 0, 59) * 60
                if sign == "-":
                    offset = -offset
        elif c == "%":
            if text[at:at + 1] != "%":
                raise bad
            at += 1
        else:
            raise ValueError("%r is a bad directive in format %r" % (c, fmt))
    if at < len(text):
        raise ValueError("unconverted data remains: %s" % text[at:])
    if pm:
        hour += 12
    if yday is not None and month == 1 and day == 1:
        from datetime import date
        d = date.fromordinal(date(year, 1, 1).toordinal() + yday - 1)
        month, day = d.month, d.day
    from datetime import date
    try:
        d = date(year, month, day)
    except ValueError:
        raise ValueError("day is out of range for month") from None
    return struct_time(year, month, day, hour, minute, second, d.weekday(), d.toordinal() - date(year, 1, 1).toordinal() + 1, -1), us, offset


def strptime(string, format="%a %b %d %H:%M:%S %Y"):
    return _strptime(string, format)[0]
