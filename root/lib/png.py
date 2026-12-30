"""Makes PNG pictures.

    data = png.encode(width, height, rgb)       # rgb: 3 bytes for each pixel, from the upper left"""
import io
from binascii import crc32

import deflate


def encode(width, height, rgb):
    rgb, row, out = memoryview(rgb), width * 3, io.BytesIO()
    with deflate.DeflateIO(out, deflate.ZLIB, 5) as f:     # 5: several times faster, and not much larger
        for y in range(height):
            f.write(b"\0")
            f.write(rgb[y * row:y * row + row])
    png = b"\x89PNG\r\n\x1a\n"
    for kind, part in (b"IHDR", width.to_bytes(4, "big") + height.to_bytes(4, "big") + b"\x08\x02\0\0\0"), (b"IDAT", out.getvalue()), (b"IEND", b""):
        png += len(part).to_bytes(4, "big") + kind + part + crc32(kind + part).to_bytes(4, "big")
    return png
