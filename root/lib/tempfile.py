"""Temporary files and folders, in /tmp."""
import os
import random
import shutil

tempdir = None


def gettempdir():
    folder = tempdir or "/tmp"
    if not os.path.isdir(folder):
        os.mkdir(folder)
    return folder


def _name(suffix, prefix, dir):
    folder = dir or gettempdir()
    while True:
        path = os.path.join(folder, (prefix or "tmp") + "".join([random.choice("abcdefghijklmnopqrstuvwxyz0123456789_") for _ in range(8)]) + (suffix or ""))
        if not os.path.exists(path):
            return path


def mktemp(suffix="", prefix="tmp", dir=None):
    return _name(suffix, prefix, dir)


def mkdtemp(suffix=None, prefix=None, dir=None):
    path = _name(suffix, prefix, dir)
    os.mkdir(path)
    return path


class NamedTemporaryFile:
    def __init__(self, mode="w+b", buffering=-1, encoding=None, newline=None, suffix=None, prefix=None, dir=None, delete=True):
        self.name = _name(suffix, prefix, dir)
        self.delete = delete
        self.closed = False
        self.file = open(self.name, mode)

    def __getattr__(self, name):
        return getattr(self.file, name)

    def __iter__(self):
        return iter(self.file)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if not self.closed:
            self.closed = True
            self.file.close()
            if self.delete and os.path.exists(self.name):
                os.remove(self.name)


TemporaryFile = NamedTemporaryFile


class TemporaryDirectory:
    def __init__(self, suffix=None, prefix=None, dir=None, ignore_cleanup_errors=False):
        self.name = mkdtemp(suffix, prefix, dir)

    def __enter__(self):
        return self.name

    def __exit__(self, *exc):
        self.cleanup()

    def cleanup(self):
        shutil.rmtree(self.name, ignore_errors=True)
