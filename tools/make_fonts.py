"""make_fonts.py: makes /lib/fonts from the Liberation fonts (Debian: fonts-liberation).

A font for Plan Π holds the outlines of the characters it can show, without hinting:
  "kolfont1", units per em, ascent, descent (positive), line gap, count    (5 x 16 bits)
  count x: character, advance (16 bits each), position of its outline (32 bits)
  outline: number of contours; for each the number of points, then the points: x * 2 + on the curve, y
All little-endian. The curves are TrueType's: between two points off the curve there is one on it."""
import os
import struct
import sys

SOURCE = "/usr/share/fonts/truetype/liberation/Liberation"
RANGES = ((0x20, 0x7E), (0xA0, 0x17F), (0x192, 0x192), (0x218, 0x21B), (0x2C6, 0x2DD), (0x370, 0x3FF), (0x400, 0x4FF), (0x1E80, 0x1E85),
          (0x1F00, 0x1FFF), (0x2010, 0x2044), (0x207F, 0x207F), (0x20AC, 0x20AC), (0x2116, 0x2122), (0x2190, 0x2195), (0x2200, 0x2265),
          (0x25A0, 0x25FF), (0xFB01, 0xFB02), (0xFFFD, 0xFFFD))


class Font:
    def __init__(self, path):
        d = self.data = open(path, "rb").read()
        self.tables = {}
        for i in range(struct.unpack(">H", d[4:6])[0]):
            tag, _, at, size = struct.unpack(">4sIII", d[12 + i * 16:28 + i * 16])
            self.tables[tag.decode()] = at
        head, hhea = self.tables["head"], self.tables["hhea"]
        self.units, self.long = self.u16(head + 18), self.u16(head + 50)
        self.ascent, self.descent, self.gap = struct.unpack(">hhh", d[hhea + 4:hhea + 10])
        self.metrics = self.u16(hhea + 34)
        self.codes = self.cmap()

    def u16(self, at): return struct.unpack(">H", self.data[at:at + 2])[0]
    def i16(self, at): return struct.unpack(">h", self.data[at:at + 2])[0]
    def u32(self, at): return struct.unpack(">I", self.data[at:at + 4])[0]

    def cmap(self):
        base = self.tables["cmap"]
        for i in range(self.u16(base + 2)):
            at = base + self.u32(base + 8 + i * 8)
            if self.u16(at) == 4:
                break
        n = self.u16(at + 6)
        ends, starts, deltas, offsets = at + 14, at + 16 + n, at + 16 + 2 * n, at + 16 + 3 * n
        out = {}
        for s in range(0, n, 2):
            start, end, delta, offset = (self.u16(t + s) for t in (starts, ends, deltas, offsets))
            for c in range(start, min(end, 0xFFFE) + 1):
                g = c if not offset else self.u16(offsets + s + offset + (c - start) * 2)
                if g or not offset:
                    g = (g + delta) & 0xFFFF
                if g:
                    out[c] = g
        return out

    def advance(self, g):
        return self.u16(self.tables["hmtx"] + min(g, self.metrics - 1) * 4)

    def outline(self, g):
        """[[(x, y, on the curve)]]"""
        loca = self.tables["loca"]
        a, b = (self.u32(loca + g * 4), self.u32(loca + g * 4 + 4)) if self.long else (self.u16(loca + g * 2) * 2, self.u16(loca + g * 2 + 2) * 2)
        if a == b:
            return []
        at = self.tables["glyf"] + a
        contours = self.i16(at)
        at += 10
        if contours < 0:
            return self.composite(at)
        ends = [self.u16(at + i * 2) for i in range(contours)]
        at += contours * 2
        at += 2 + self.u16(at)
        flags, count = [], ends[-1] + 1
        while len(flags) < count:
            f = self.data[at]
            at += 1
            flags.append(f)
            if f & 8:
                flags += [f] * self.data[at]
                at += 1
        axes = []
        for short, same in (2, 16), (4, 32):
            v, values = 0, []
            for f in flags:
                if f & short:
                    v += self.data[at] if f & same else -self.data[at]
                    at += 1
                elif not f & same:
                    v += self.i16(at)
                    at += 2
                values.append(v)
            axes.append(values)
        points = [(x, y, f & 1) for x, y, f in zip(axes[0], axes[1], flags)]
        return [points[s:e + 1] for s, e in zip([0] + [e + 1 for e in ends], ends)]

    def composite(self, at):
        out = []
        while True:
            flags, g = self.u16(at), self.u16(at + 2)
            at += 4
            if flags & 1:
                dx, dy = self.i16(at), self.i16(at + 2)
                at += 4
            else:
                dx, dy = struct.unpack("bb", self.data[at:at + 2])
                at += 2
            assert flags & 2, "placed by points"
            a, b, c, d = 1, 0, 0, 1
            f = lambda: self.i16(at) / 16384
            if flags & 8:
                a = d = f(); at += 2
            elif flags & 0x40:
                a = f(); at += 2; d = f(); at += 2
            elif flags & 0x80:
                a = f(); at += 2; b = f(); at += 2; c = f(); at += 2; d = f(); at += 2
            out += [[(round(a * x + c * y) + dx, round(b * x + d * y) + dy, on) for x, y, on in contour] for contour in self.outline(g)]
            if not flags & 0x20:
                return out


def convert(source, to):
    font = Font(source)
    codes = [c for a, b in RANGES for c in range(a, b + 1) if c in font.codes]
    entries, outlines, at, known = b"", b"", 18 + 8 * len(codes), {}
    for c in codes:
        g = font.codes[c]
        if g not in known:
            known[g] = at + len(outlines)
            contours = [p for p in font.outline(g) if len(p) > 1]
            outlines += struct.pack("<H", len(contours))
            for points in contours:
                outlines += struct.pack("<H", len(points)) + b"".join(struct.pack("<hh", x * 2 + on, y) for x, y, on in points)
        entries += struct.pack("<HHI", c, font.advance(g), known[g])
    with open(to, "wb") as f:
        f.write(b"kolfont1" + struct.pack("<5H", font.units, font.ascent, -font.descent, font.gap, len(codes)) + entries + outlines)
    print(to, len(codes), "characters", at + len(outlines), "bytes")


if __name__ == "__main__":
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../root/lib/fonts")
    os.makedirs(folder, exist_ok=True)
    for name in "Sans", "Serif", "Mono":
        for style, ending in ("Regular", ""), ("Bold", "-bold"), ("Italic", "-italic"), ("BoldItalic", "-bold-italic"):
            convert(f"{SOURCE}{name}-{style}.ttf", f"{folder}/{name.lower()}{ending}.font")
