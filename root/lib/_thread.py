"""Locks. Plan Π has no threads, so they never have to wait for another one."""
from threading import Lock as allocate_lock, Lock as LockType, RLock, get_ident, _no_threads

error = RuntimeError
TIMEOUT_MAX = 4294967.0


def start_new_thread(f, args, kw=None):
    _no_threads()
