"""Random values for passwords and keys, from the kernel's generator."""
import os
from base64 import urlsafe_b64encode
from hmac import compare_digest

DEFAULT_ENTROPY = 32


def token_bytes(n=None):
    return os.urandom(DEFAULT_ENTROPY if n is None else n)


def token_hex(n=None):
    return token_bytes(n).hex()


def token_urlsafe(n=None):
    return urlsafe_b64encode(token_bytes(n)).rstrip(b"=\n").decode()


def randbits(k):
    return int.from_bytes(os.urandom((k + 7) // 8), "big") >> (-k % 8) if k else 0


def randbelow(limit):
    if limit <= 0:
        raise ValueError("Upper bound must be positive.")
    bits = limit.bit_length()
    while True:
        n = randbits(bits)
        if n < limit:
            return n


def choice(sequence):
    return sequence[randbelow(len(sequence))]
