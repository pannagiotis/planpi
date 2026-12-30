"""fetch <address> [file]    gets something from the web; prints it without a file
      -h: only the headers"""
import sys

from command import Command
from http.client import HTTPException
from urllib.request import Request, urlopen

c = Command(__doc__, "h", least=1)
url = c.names[0]
if "://" not in url:
    url = "https://" + url
try:
    with urlopen(Request(url, method="HEAD" if c.h else None)) as answer:
        if c.h:
            print(answer.status, answer.reason)
            for name, value in answer.headers.items():
                print(f"{name}: {value}")
        elif len(c.names) > 1:
            size = 0
            with open(c.names[1], "wb") as f:
                while True:
                    data = answer.read1()
                    if not data:
                        break
                    size += f.write(data)
            print(f"{size} bytes")
        else:
            rest = b""
            while True:
                data = answer.read1()
                if not data:
                    break
                data = rest + data
                cut = data.rfind(b"\n") + 1         # not in the middle of a character
                rest = data[cut:]
                sys.stdout.write(data[:cut].decode("utf-8", "replace"))
            sys.stdout.write(rest.decode("utf-8", "replace"))
except (OSError, HTTPException, ValueError) as e:
    c.error(e)
c.end()
