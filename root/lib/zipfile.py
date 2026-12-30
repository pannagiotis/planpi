"""Zip archives: ZipFile("a.zip").extractall("folder")"""
import io
import os
import struct
import sys
import time
from binascii import crc32

import deflate

ZIP_STORED, ZIP_DEFLATED, ZIP_BZIP2, ZIP_LZMA = 0, 8, 12, 14
ZIP64_LIMIT = (1 << 31) - 1


class BadZipFile(Exception):
    pass


class LargeZipFile(Exception):
    pass


error = BadZipfile = BadZipFile


class ZipInfo:
    def __init__(self, filename="NoName", date_time=(1980, 1, 1, 0, 0, 0)):
        self.orig_filename = filename
        self.filename = filename.partition("\0")[0]
        self.date_time = date_time
        self.compress_type, self.comment, self.extra = ZIP_STORED, b"", b""
        self.create_system, self.flag_bits, self.external_attr = 3, 0, 0
        self.CRC = self.compress_size = self.file_size = self.header_offset = 0

    def is_dir(self):
        return self.filename.endswith("/")

    def __repr__(self):
        return "<ZipInfo filename=%r file_size=%d>" % (self.filename, self.file_size)


def is_zipfile(file):
    try:
        ZipFile(file)
        return True
    except (BadZipFile, OSError):
        return False


def _exactly(f, n):
    data = f.read(n)
    if len(data) != n:
        raise BadZipFile("Truncated file header")
    return data


class ZipFile:
    def __init__(self, file, mode="r", compression=ZIP_STORED, allowZip64=True, compresslevel=None, *, strict_timestamps=True, metadata_encoding=None):
        if mode not in ("r", "w", "x", "a"):
            raise ValueError("ZipFile requires mode 'r', 'w', 'x', or 'a'")
        self.mode, self.compression, self.comment, self.filename = mode, compression, b"", None
        self.filelist, self.NameToInfo = [], {}
        self._own = isinstance(file, str) or hasattr(file, "__fspath__")
        if self._own:
            self.filename = os.fspath(file)
            old = mode == "a" and os.path.exists(self.filename)
            file = open(self.filename, "r+b" if old else {"r": "rb", "x": "xb"}.get(mode, "w+b"))
        self.fp = file
        self._start = 0
        try:
            if mode in "ra":
                file.seek(0, 2)
                if mode == "r" or file.tell():
                    self._index()
            if mode == "a":
                file.seek(self._start)
        except BaseException:
            self._drop()
            raise

    def _index(self):
        f = self.fp
        size = f.seek(0, 2)
        size = f.tell() if size is None else size
        n = min(size, 22 + 65535)
        f.seek(size - n)
        end = _exactly(f, n)
        at = end.rfind(b"PK\5\6")
        if at < 0 or at + 22 > n:
            raise BadZipFile("File is not a zip file")
        count, length, start, rest = struct.unpack("<HIIH", end[at + 10:at + 22])
        if start == 0xffffffff or count == 0xffff:
            raise BadZipFile("zip files that large are not supported")
        self.comment = end[at + 22:at + 22 + rest]
        before = size - n + at - length - start         # something can be in front of an archive
        if before < 0:
            raise BadZipFile("Bad offset for central directory")
        self._start = start + before
        f.seek(self._start)
        data = _exactly(f, length)
        at = 0
        while at < length:
            if data[at:at + 4] != b"PK\1\2" or at + 46 > length:
                raise BadZipFile("Bad magic number for central directory")
            _, system, _, flags, method, clock, day, crc, packed, size, n, extra, comment, _, _, outside, offset = struct.unpack("<BBHHHHHIIIHHHHHII", data[at + 4:at + 46])
            name = data[at + 46:at + 46 + n]
            info = ZipInfo(name.decode("utf-8" if flags & 0x800 else "latin-1", "replace"),
                           ((day >> 9) + 1980, day >> 5 & 15, day & 31, clock >> 11, clock >> 5 & 63, (clock & 31) * 2))
            info.create_system, info.flag_bits, info.compress_type, info.CRC, info.external_attr = system, flags, method, crc, outside
            info.compress_size, info.file_size, info.header_offset = packed, size, offset + before
            info.extra, info.comment = data[at + 46 + n:at + 46 + n + extra], data[at + 46 + n + extra:at + 46 + n + extra + comment]
            self.filelist.append(info)
            self.NameToInfo[info.filename] = info
            at += 46 + n + extra + comment

    def namelist(self):
        return [i.filename for i in self.filelist]

    def infolist(self):
        return self.filelist

    def getinfo(self, name):
        if name not in self.NameToInfo:
            raise KeyError("There is no item named %r in the archive" % name)
        return self.NameToInfo[name]

    def read(self, name, pwd=None):
        """The contents. Never more than the archive says it is."""
        info = name if isinstance(name, ZipInfo) else self.getinfo(name)
        if self.fp is None:
            raise ValueError("Attempt to use ZIP archive that was already closed")
        if info.flag_bits & 1:
            raise RuntimeError("File %r is encrypted, password required for extraction" % info.filename)
        back = self.fp.tell()
        self.fp.seek(info.header_offset)
        head = _exactly(self.fp, 30)
        if head[:4] != b"PK\3\4":
            raise BadZipFile("Bad magic number for file header")
        n, extra = struct.unpack("<HH", head[26:30])
        _exactly(self.fp, n + extra)
        data = _exactly(self.fp, info.compress_size)
        self.fp.seek(back)
        if info.compress_type == ZIP_DEFLATED:
            try:
                with deflate.DeflateIO(io.BytesIO(data), deflate.RAW, 15) as f:
                    data = f.read(info.file_size + 1) if info.file_size else b""
            except (OSError, EOFError):
                raise BadZipFile("Bad data for file %r" % info.filename)
        elif info.compress_type != ZIP_STORED:
            raise NotImplementedError("That compression method is not supported")
        if len(data) != info.file_size or crc32(data) != info.CRC:
            raise BadZipFile("Bad CRC-32 for file %r" % info.filename)
        return data

    def open(self, name, mode="r", pwd=None, *, force_zip64=False):
        if mode == "w":
            return _Member(self, name)
        return io.BytesIO(self.read(name))

    def testzip(self):
        for info in self.filelist:
            try:
                self.read(info)
            except BadZipFile:
                return info.filename

    def extract(self, member, path=None, pwd=None):
        info = member if isinstance(member, ZipInfo) else self.getinfo(member)
        parts = [p for p in info.filename.replace("\\", "/").split("/") if p not in ("", ".", "..")]    # never outside
        to = os.path.join(os.getcwd() if path is None else os.fspath(path), *parts)
        if info.is_dir():
            os.makedirs(to, exist_ok=True)
        else:
            os.makedirs(os.path.dirname(to), exist_ok=True)
            data = self.read(info)
            with open(to, "wb") as f:
                f.write(data)
        return to

    def extractall(self, path=None, members=None, pwd=None):
        for m in members or self.filelist:
            self.extract(m, path)

    def printdir(self, file=None):
        print("%-46s %19s %12s" % ("File Name", "Modified    ", "Size"), file=file or sys.stdout)
        for i in self.filelist:
            print("%-46s %d-%02d-%02d %02d:%02d:%02d %12d" % ((i.filename,) + tuple(i.date_time[:6]) + (i.file_size,)), file=file or sys.stdout)

    def writestr(self, name, data, compress_type=None, compresslevel=None):
        if self.mode == "r":
            raise ValueError("write() requires mode 'w', 'x', or 'a'")
        info = name if isinstance(name, ZipInfo) else ZipInfo(name, tuple(time.localtime()[:6]))
        method = compress_type if compress_type is not None else info.compress_type if isinstance(name, ZipInfo) else self.compression
        data = data.encode() if isinstance(data, str) else bytes(data)
        packed = data
        if method == ZIP_DEFLATED and data:
            out = io.BytesIO()
            with deflate.DeflateIO(out, deflate.RAW, 12) as f:
                f.write(data)
            packed = out.getvalue()
        info.compress_type = method = method if method == ZIP_STORED or data else ZIP_STORED
        info.CRC, info.compress_size, info.file_size, info.flag_bits = crc32(data), len(packed), len(data), 0x800
        info.header_offset = self._start
        raw = info.filename.encode()
        head = b"PK\3\4" + self._fields(info) + struct.pack("<HH", len(raw), 0) + raw
        self.fp.write(head)
        self.fp.write(packed)
        self._start += len(head) + len(packed)
        self.filelist.append(info)
        self.NameToInfo[info.filename] = info

    @staticmethod
    def _fields(i):
        y, month, d, h, m, s = i.date_time[:6]
        return struct.pack("<HHHHHIII", 20, i.flag_bits, i.compress_type, h << 11 | m << 5 | s // 2, max(y - 1980, 0) << 9 | month << 5 | d, i.CRC, i.compress_size, i.file_size)

    def write(self, filename, arcname=None, compress_type=None, compresslevel=None):
        name = os.fspath(arcname if arcname is not None else filename).lstrip("/")
        if os.path.isdir(filename):
            self.mkdir(name)
            return
        with open(filename, "rb") as f:
            self.writestr(name, f.read(), compress_type)

    def mkdir(self, name, mode=511):
        self.writestr(ZipInfo(name.rstrip("/") + "/"), b"")

    def _drop(self):
        if self._own and self.fp:
            self.fp.close()
        self.fp = None

    def close(self):
        if self.fp is None:
            return
        try:
            if self.mode != "r":
                start = self._start
                size = 0
                for i in self.filelist:
                    raw = i.filename.encode()
                    entry = b"PK\1\2" + struct.pack("<H", 0x314) + self._fields(i) + struct.pack("<HHHHHII", len(raw), len(i.extra), len(i.comment), 0, 0, i.external_attr, i.header_offset)
                    size += self.fp.write(entry + raw + i.extra + i.comment)
                self.fp.write(b"PK\5\6" + struct.pack("<HHHHIIH", 0, 0, len(self.filelist), len(self.filelist), size, start, len(self.comment)) + self.comment)
        finally:
            self._drop()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class _Member(io.BytesIO):
    """What open(name, "w") gives: goes into the archive when it is closed."""

    def __init__(self, archive, name):
        super().__init__()
        self._to = archive, name

    def close(self):
        if self._to:
            archive, name = self._to
            self._to = None
            archive.writestr(name, self.getvalue())

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
