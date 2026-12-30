from array import array
import struct
tests = '''
bytearray([1]) * 3
3 * bytearray(b"ab")
bytearray(b"a") + b"b"
b"a" + bytearray(b"b")
bytearray(b"%d-%s") % (3, b"x")
b"%05.1f|%r" % (2.5, "x")
bytearray(b"abc").find(b"c")
bytearray(b"abc").find(99)
bytearray(b"a,b").split(b",")
bytearray(b" a ").strip()
bytearray(b"abc").upper()
bytearray(b"abc").hex("-")
bytearray(b"abc").decode()
bytearray(b"-").join([b"a", bytearray(b"b")])
bytearray(b"abc").replace(b"b", b"xx")
bytearray(b"abcb").count(b"b")
bytearray(b"abc").startswith(b"ab")
bytearray(b"abc").index(b"c")
bytearray(b"abc") == b"abc"
bytearray(b"abc") < b"abd"
bytearray(b"abc")[::-1]
bytearray(b"abc")[-1]
bytearray(b"abc")[1:]
bytearray("é", "utf-8")
bytearray(3)
bytearray(range(4))
bytearray.fromhex("01 ff")
bytearray(b"abc").partition(b"b")
bytearray(b"abc").zfill(5)
bytearray(b"abc").center(7, b"*")
bytearray(b"ab").translate(bytes(range(256)))
bytearray(b"a\\nb").splitlines()
list(bytearray(b"ab"))
b"b" in bytearray(b"abc")
98 in bytearray(b"abc")
sum(bytearray(b"ab"))
bool(bytearray()), bool(bytearray(1))
hash(bytearray())
bytearray([256])
bytearray(["a"])
repr(bytearray(b"a'\\x00"))
bytes(bytearray(b"q"))
array("i", [1, 2]) * 2
array("i", [1]) + array("i", [2])
array("i", [1, 2, 3])[::-1]
array("d", [1, 2.5])
array("i", [1, 2]).tolist()
array("i", [1, 2]) == array("l", [1, 2])
array("i", [1, 2]).index(2)
array("i", [1, 2, 1]).count(1)
array("i", [1, 2]).tobytes()
array("i", [1, 2]).itemsize, array("i").typecode
array("i", "ab")
array("b", [200])
array("z")
array("i")
2 in array("i", [1, 2])
memoryview(b"abcd")[1:3].tobytes()
bytes(memoryview(b"abcd")[::2])
memoryview(b"abc").tolist()
memoryview(b"abc") == b"abc"
len(memoryview(b"abc")), memoryview(b"abc").nbytes, memoryview(b"abc").itemsize, memoryview(b"abc").format
memoryview(b"abc").readonly, memoryview(bytearray(1)).readonly
memoryview(b"ab").hex()
memoryview(bytearray(8)).cast("I").tolist()
bytearray(b"a") * -1
'''
for t in tests.strip().split("\n"):
    try:
        print(t, "=>", repr(eval(t)))
    except Exception as e:
        print(t, "=>", type(e).__name__, e)
def do(code, start=b"abcdefgh"):
    b = bytearray(start) if isinstance(start, bytes) else start
    try:
        exec(code, globals(), {"b": b} if 0 else (d := {"b": b}))
        print(code, "=>", d["b"], d["b"] is b)
    except Exception as e:
        print(code, "=>", type(e).__name__, e)
for code in '''b *= 2
b += b"x"
b += [1, 2]
b += 1
b[1:3] = b"XYZ"
b[1:3] = []
b[1:1] = [65, 66]
b[::2] = b"1234"
b[::2] = b"123"
b[::-1] = b"12345678"
b[1::3] = bytes(3)
b[2] = 300
b[2] = "a"
b[20] = 1
b[-1] = 65
del b[0]
del b[1:3]
del b[::2]
del b[::-3]
del b[20]
b.append(1)
b.append(256)
b.extend(b"12")
b.extend([1, 2])
b.extend(range(3))
b.insert(1, 65)
b.pop()
b.pop(0)
b.pop(50)
b.remove(99)
b.remove(1)
b.reverse()
b.clear()
b[:] = b
b[2:5] = b[0:8]
b[3:] = (x for x in b"zz")
b = b.copy()
m = memoryview(b); m[0] = 65; m[1:3] = b"zz"
m = memoryview(b); m[1:3] = b"z"
m = memoryview(bytes(b)); m[0] = 1'''.split("\n"):
    do(code)
for code in '''b *= 2
b += b
b[1:2] = array("i", [7, 8, 9])
b[1:2] = [1]
b[::2] = array("i", [0, 0])
b.append(2**40)
b.append("a")
b.append(1.5)
del b[1]
del b[::2]
b.insert(1, 5)
b.insert(-1, 5)
b.pop()
b.remove(2)
b.reverse()
b.extend([4, 5])
b.extend(array("i", [1]))
b.extend(array("b", [1]))
b.frombytes(b"1234")
b.frombytes(b"123")
b.fromlist([1, 2])
b.byteswap()'''.split("\n"):
    do(code, array("i", [1, 2, 3, 4]))
buf = bytearray(8); struct.pack_into("<HH", buf, 2, 1, 2); print(buf, struct.unpack_from("<H", buf, 4))
