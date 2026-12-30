"""What sys has besides what is built in."""
from collections import namedtuple as _t

prefix = base_prefix = exec_prefix = base_exec_prefix = "/"
warnoptions, path_hooks, path_importer_cache = [], [], {}
dont_write_bytecode = True
pycache_prefix = None
api_version = 1013
copyright = "MicroPython is under the MIT licence."
flags = _t("flags", "debug inspect interactive optimize dont_write_bytecode no_user_site no_site ignore_environment verbose bytes_warning quiet hash_randomization isolated dev_mode utf8_mode")(
    0, 0, 0, 0, 1, 1, 1, 1, 0, 0, 0, 0, 0, False, 1)
float_info = _t("float_info", "max max_exp max_10_exp min min_exp min_10_exp dig mant_dig epsilon radix rounds")(
    1.7976931348623157e308, 1024, 308, 2.2250738585072014e-308, -1021, -307, 15, 53, 2.220446049250313e-16, 2, 1)
int_info = _t("int_info", "bits_per_digit sizeof_digit")(16, 2)


def getfilesystemencoding():
    return "utf-8"


def getfilesystemencodeerrors():
    return "strict"


def is_finalizing():
    return False


def getrefcount(x):
    return 2


def audit(*args):
    pass


def displayhook(value):
    if value is not None:
        print(repr(value))


def excepthook(kind, value, tb):
    import sys
    sys.print_exception(value, sys.stderr)


__excepthook__ = excepthook
