#!/usr/bin/env python3
"""Reads the files on a Plan Π disk image, on your own computer. It never changes the image.

    python3 tools/disk.py disk.img list
    python3 tools/disk.py disk.img extract FOLDER

Use it while Plan Π is off, or after "sync". src/store.c describes the format.
"""
import os
import re
import struct
import sys
import zlib

SECTOR = 512
RECORD = struct.Struct("<5I64s")


def valid(header):
    return zlib.crc32(header[:-4]) == struct.unpack("<I", header[-4:])[0]


def read_half(f, start, sectors, generation):
    """Returns {id: (parent, kind, time, name, data)}, or None if there is no whole tree."""
    entries, number, at, end = {}, 0, start + 1, start + sectors
    while at + 1 < end:
        f.seek(at * SECTOR)
        header = f.read(24)
        if len(header) < 24 or not valid(header):
            break
        magic, gen, num, size, crc, _ = struct.unpack("<6I", header)
        if (magic, gen, num) != (0x48435442, generation, number + 1) or size > (end - at - 1) * SECTOR:
            break
        f.seek((at + 1) * SECTOR)
        data = f.read(size)
        if zlib.crc32(data) != crc:
            break
        pos = 0
        while pos < size:
            id, parent, kind, length, mtime, name = RECORD.unpack_from(data, pos)
            pos += RECORD.size
            entries[id] = parent, kind, mtime, name.split(b"\0")[0].decode("utf-8", "replace"), data[pos:pos + length]
            pos += (length + 3) & ~3
        number = num
        at += 1 + (size + SECTOR - 1) // SECTOR
    return entries if number else None


def load(image):
    """Returns [(path, is folder, time, data)], folders before what is in them."""
    with open(image, "rb") as f:
        label = f.read(SECTOR)
        m = re.match(rb"[A-Za-z]{1,15} disk 1\n(\d+)", label)
        if not m:
            sys.exit(f"{image}: not a Plan Π disk")
        sectors = int(m[1])
        halves = []
        for start in 8, 8 + sectors:
            f.seek(start * SECTOR)
            header = f.read(16)
            magic, generation, _, _ = struct.unpack("<4I", header)
            if magic == 0x464C4148 and valid(header):
                halves.append((generation, start))
        for generation, start in sorted(halves, reverse=True):
            entries = read_half(f, start, sectors, generation)
            if entries is not None:
                break
        else:
            sys.exit(f"{image}: no files, or damaged")
    children = {}
    for id, (parent, kind, mtime, name, data) in entries.items():
        if kind in (1, 2):
            children.setdefault(parent, []).append((name, id, kind == 2, mtime, data))
    out = []

    def walk(id, path):
        for name, child, folder, mtime, data in sorted(children.get(id, []), key=lambda c: c[0]):
            if name in ("", ".", "..") or "/" in name:
                sys.exit(f"damaged: a file is called {name!r}")
            out.append((f"{path}/{name}", folder, mtime, data))
            if folder:
                walk(child, f"{path}/{name}")

    walk(0, "")
    return out


def main():
    if len(sys.argv) == 3 and sys.argv[2] == "list":
        for path, folder, _, data in load(sys.argv[1]):
            print(f"{'folder' if folder else len(data):>9}  {path}")
    elif len(sys.argv) == 4 and sys.argv[2] == "extract":
        if os.path.exists(sys.argv[3]):
            sys.exit(f"{sys.argv[3]} exists already")
        os.mkdir(sys.argv[3])
        for path, folder, mtime, data in load(sys.argv[1]):
            target = sys.argv[3] + path
            if folder:
                os.mkdir(target)
            else:
                with open(target, "xb") as f:
                    f.write(data)
                os.utime(target, (mtime, mtime))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
