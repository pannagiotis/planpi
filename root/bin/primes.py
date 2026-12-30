"""primes [limit]: sieve of Eratosthenes."""
from command import Command

names = Command(__doc__).names
limit = int(names[0]) if names else 100
prime = bytearray([1]) * (limit + 1)
prime[:2] = bytes(len(prime[:2]))
for i in range(2, int(limit ** 0.5) + 1):
    if prime[i]:
        prime[i * i::i] = bytes(len(range(i * i, limit + 1, i)))
if limit <= 1000:
    print(*(i for i in range(limit + 1) if prime[i]))
print(f"{sum(prime)} primes up to {limit}")
