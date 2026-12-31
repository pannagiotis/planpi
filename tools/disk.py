#!/usr/bin/env python3
"""Reads the files on a Plan Π disk image, on your own computer. It never changes the image.

    python3 tools/disk.py disk.img list
    python3 tools/disk.py disk.img extract FOLDER
    python3 tools/disk.py disk.img check            # reads everything, and says which files are damaged

Use it while Plan Π is off, or after "sync". src/store.c describes the format.
"""
import os
import re
import struct
import sys
import zlib

SECTOR = 512
RECORD, OLD_RECORD = struct.Struct("<6I"), struct.Struct("<5I64s")
BLOCK = 32768


def valid(header):
    return zlib.crc32(header[:-4]) == struct.unpack("<I", header[-4:])[0]


class Blocks:
    """What is in a large file: its size, and place and checksum of each block."""

    def __init__(self, image, first, data):
        self.image, self.first, self.size = image, first, struct.unpack_from("<I", data)[0]
        self.places = list(struct.iter_unpack("<II", data[4:]))

    def __len__(self):
        return self.size

    def pieces(self):
        """Yields them; None for one that is damaged."""
        with open(self.image, "rb") as f:
            for i in range((self.size + BLOCK - 1) // BLOCK):
                at, crc = self.places[i] if i < len(self.places) else (0, 0)
                size = min(BLOCK, self.size - i * BLOCK)
                if not at:
                    yield bytes(size)
                    continue
                f.seek(self.first * SECTOR + (at - 1) * BLOCK)
                data = f.read(BLOCK)
                yield data[:size] if len(data) == BLOCK and zlib.crc32(data) == crc else None


def read_half(f, start, sectors, generation, old, behind):
    """Returns {id: (parent, kind, time, name, data)}, or None if there is no whole tree. old: as until 0.47."""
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
            if old:
                id, parent, kind, length, mtime, name = OLD_RECORD.unpack_from(data, pos)
                pos += OLD_RECORD.size
                name = name.split(b"\0")[0]
            else:
                id, parent, kind, length, mtime, letters = RECORD.unpack_from(data, pos)
                pos += RECORD.size
                name = data[pos:pos + letters]
                pos += (letters + 3) & ~3
            contents = data[pos:pos + length]
            entries[id] = parent, 1 if kind == 4 else kind, mtime, name.decode("utf-8", "replace"), Blocks(f.name, behind, contents) if kind == 4 else contents
            pos += (length + 3) & ~3
        number = num
        at += 1 + (size + SECTOR - 1) // SECTOR
    return entries if number else None


def load(image):
    """Returns [(path, is folder, time, data)], folders before what is in them."""
    with open(image, "rb") as f:
        label = f.read(SECTOR)
        m = re.match(rb"[A-Za-z]{1,15} disk [12]\n(\d+)", label)
        if not m:
            sys.exit(f"{image}: not a Plan Π disk")
        sectors = int(m[1])
        halves = []
        for start in 8, 8 + sectors:
            f.seek(start * SECTOR)
            header = f.read(16)
            magic, generation, _, _ = struct.unpack("<4I", header)
            if magic in (0x464C4148, 0x32464C48) and valid(header):
                halves.append((generation, start, magic == 0x464C4148))
        for generation, start, old in sorted(halves, reverse=True):
            entries = read_half(f, start, sectors, generation, old, 8 + 2 * sectors)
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
    elif len(sys.argv) == 3 and sys.argv[2] == "check":
        files = [(path, data) for path, folder, _, data in load(sys.argv[1]) if not folder]
        bad = [path for path, data in files if isinstance(data, Blocks) and None in data.pieces()]
        print("\n".join(f"damaged: {path}" for path in bad) or f"{len(files)} files, all of them whole")
        sys.exit(bool(bad))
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
                    for piece in data.pieces() if isinstance(data, Blocks) else [data]:
                        if piece is None:
                            print(f"{path} is damaged: a part of it is only zeros here", file=sys.stderr)
                        f.write(piece or bytes(min(BLOCK, len(data) - f.tell())))
                os.utime(target, (mtime, mtime))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
