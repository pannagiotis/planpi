"""ping <host> [-n 4]        asks a computer whether it is there, and measures how long the answer takes"""
import socket
import time

from command import Command

c = Command(__doc__, "", "n", least=1)
me = int.from_bytes(b"ko", "big") ^ time.ticks_us() & 0xFFFF
try:
    address = socket.gethostbyname(c.names[0])
    s = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP)
    s.settimeout(2)
    count = c.number("n", 4)
    answers = 0
    for n in range(1, count + 1):
        head = bytes([8, 0, 0, 0, me >> 8, me & 255, n >> 8 & 255, n & 255])
        start = time.ticks_us()
        try:
            s.sendto(head + b"planpi" * 8, (address, 0))
            while True:
                data, (source, _) = s.recvfrom(1500)
                if data[4:8] == head[4:]:
                    break
            answers += 1
            print(f"{source}: {time.ticks_diff(time.ticks_us(), start) / 1000:.1f} ms")
        except TimeoutError:
            print(f"{address}: no answer")
        if n < count:
            time.sleep(1)
    if not answers:
        c.failed = True
except OSError as e:
    c.error(f"{c.names[0]}: {e}")
c.end()
