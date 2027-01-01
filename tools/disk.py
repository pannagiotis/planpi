#!/usr/bin/env python3
"""Reads the files on a Plan Π disk image, on your own computer. It never changes the image.

    python3 tools/disk.py disk.img list
    python3 tools/disk.py disk.img extract FOLDER
    python3 tools/disk.py disk.img check            # reads everything, and says which files are damaged
    python3 tools/disk.py disk.img extract FOLDER 2026/1231        # as the files were in that snapshot

Use it while Plan Π is off, or after "sync". src/store.c describes the format.
"""
import os
import re
import struct
import sys
import zlib

SECTOR = 512
RECORD, MIDDLE_RECORD, OLD_RECORD = struct.Struct("<8I"), struct.Struct("<6I"), struct.Struct("<5I64s")
KINDS = {0x464C4148: 1, 0x32464C48: 2, 0x33464C48: 3}        # of a half: until 0.47, 0.48, since 0.49
BLOCK = 32768


def valid(header):
    return zlib.crc32(header[:-4]) == struct.unpack("<I", header[-4:])[0]


class Blocks:
    """What is in a large file: its size, and place and checksum of each block."""

    def __init__(self, image, first, data):
        self.image, self.first, self.size = image, first, struct.unpack_from("<I", data)[0]
        self.places = list(struct.iter_unpack("<II", data[4:]))
        self.skip = 0                           # where it begins in its first block; only in snapshots
        self.snapshot = False

    def __len__(self):
        return self.size

    def pieces(self):
        """Yields them; None for one that is damaged."""
        with open(self.image, "rb") as f:
            left, skip, i = self.size, self.skip, 0
            while left:
                at, crc = self.places[i] if i < len(self.places) else (0, 0)
                size = min(BLOCK - skip, left)
                if not at:
                    yield bytes(size) if crc != 1 else None
                else:
                    f.seek(self.first * SECTOR + (at - 1) * BLOCK)
                    data = f.read(BLOCK)
                    yield data[skip:skip + size] if len(data) == BLOCK and zlib.crc32(data) == crc else None
                left, skip, i = left - size, 0, i + 1


def in_snapshot(blocks):
    """What is in a snapshot, as load() returns it. src/snapshots.c describes it."""
    pieces = list(blocks.pieces())
    if None in pieces:
        sys.exit("that snapshot is damaged")
    data = b"".join(pieces)
    magic, entries, end, table, count, _, _, _ = struct.unpack_from("<8I", data)
    if magic != 0x31504E53:
        sys.exit("that isn't a snapshot")
    places = list(struct.iter_unpack("<II", data[table:table + 8 * count]))
    out, at, folders = [], 32, [""]
    for _ in range(entries):
        first, size, mtime, skip, depth, folder, length = struct.unpack_from("<3I4H", data, at)
        name = data[at + 20:at + 20 + length].decode("utf-8", "replace")
        at += 20 + (length + 3 & ~3)
        if name in ("", ".", "..") or "/" in name or depth >= len(folders):
            sys.exit(f"damaged: a file is called {name!r}")
        path = f"{folders[depth]}/{name}"
        folders[depth + 1:] = [path] if folder else []
        file = Blocks(blocks.image, blocks.first, struct.pack("<I", size))
        file.skip, file.places = skip, places[first:first + (skip + size + BLOCK - 1) // BLOCK]
        out.append((path, bool(folder), mtime, b"" if folder else file))
    return out


def read_half(f, start, sectors, generation, half_kind, behind):
    """Returns {id: (parent, kind, time, name, data)}, or None if there is no whole tree. half_kind: see KINDS."""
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
        if half_kind < 3 and zlib.crc32(data) != crc:
            break
        pos, chain, good, found = 0, 0, True, []
        while pos < size:
            if half_kind == 3:
                begin = pos
                if size - pos < RECORD.size:
                    good = False
                    break
                head, checksum, id, parent, kind, length, mtime, letters = RECORD.unpack_from(data, pos)
                pos += RECORD.size
                name = data[pos:pos + letters]
                pos += (letters + 3) & ~3
                if zlib.crc32(data[begin + 4:begin + RECORD.size] + name, generation) != head or zlib.crc32(data[pos:pos + length]) != checksum:
                    good = False
                    break
                chain = zlib.crc32(data[begin:begin + 4], chain)
            elif half_kind == 1:
                id, parent, kind, length, mtime, name = OLD_RECORD.unpack_from(data, pos)
                pos += OLD_RECORD.size
                name = name.split(b"\0")[0]
            else:
                id, parent, kind, length, mtime, letters = MIDDLE_RECORD.unpack_from(data, pos)
                pos += MIDDLE_RECORD.size
                name = data[pos:pos + letters]
                pos += (letters + 3) & ~3
            contents = data[pos:pos + length]
            blocks = Blocks(f.name, behind, contents) if kind in (4, 5) else contents
            if kind == 5:
                blocks.snapshot = True
            found.append((id, (parent, 1 if kind in (4, 5) else kind, mtime, name.decode("utf-8", "replace"), blocks)))
            pos += (length + 3) & ~3
        if half_kind == 3 and (not good or chain != crc):
            print(f"{f.name}: a part of it can't be read; Plan Π repairs that when it starts", file=sys.stderr)
            break
        entries.update(found)
        number = num
        at += 1 + (size + SECTOR - 1) // SECTOR
    return entries if number else None


def load(image):
    """Returns [(path, is folder, time, data)], folders before what is in them."""
    with open(image, "rb") as f:
        label = f.read(SECTOR)
        m = re.match(rb"[A-Za-z]{1,15} disk [123]\n(\d+)", label)
        if not m:
            sys.exit(f"{image}: not a Plan Π disk")
        sectors = int(m[1])
        halves = []
        for start in 8, 8 + sectors:
            f.seek(start * SECTOR)
            header = f.read(16)
            magic, generation, _, _ = struct.unpack("<4I", header)
            if magic in KINDS and valid(header):
                halves.append((generation, start, KINDS[magic]))
        for generation, start, half_kind in sorted(halves, reverse=True):
            entries = read_half(f, start, sectors, generation, half_kind, 8 + 2 * sectors)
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
            print(f"{'folder' if folder else 'snapshot' if getattr(data, 'snapshot', False) else len(data):>9}  {path}")
    elif len(sys.argv) == 3 and sys.argv[2] == "check":
        files = [(path, data) for path, folder, _, data in load(sys.argv[1]) if not folder]
        for path, data in list(files):
            if getattr(data, "snapshot", False) and None not in data.pieces():
                files += [(path + inner, there) for inner, folder, _, there in in_snapshot(data) if not folder]
        bad = [path for path, data in files if isinstance(data, Blocks) and None in data.pieces()]
        print("\n".join(f"damaged: {path}" for path in bad) or f"{len(files)} files, all of them whole")
        sys.exit(bool(bad))
    elif len(sys.argv) in (4, 5) and sys.argv[2] == "extract":
        there = load(sys.argv[1])
        if len(sys.argv) == 5:
            one = [data for path, _, _, data in there if path == "/snapshots/" + sys.argv[4] and getattr(data, "snapshot", False)]
            if not one:
                sys.exit(f"there is no snapshot {sys.argv[4]}")
            there = in_snapshot(one[0])
        if os.path.exists(sys.argv[3]):
            sys.exit(f"{sys.argv[3]} exists already")
        os.mkdir(sys.argv[3])
        for path, folder, mtime, data in there:
            if getattr(data, "snapshot", False):
                continue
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
