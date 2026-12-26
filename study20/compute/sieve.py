"""Count primes below N and sum them."""
N = 3000000
flags = [True] * N
flags[0] = flags[1] = False
for i in range(2, 1733):
    if flags[i]:
        for j in range(i * i, N, i):
            flags[j] = False
print(sum(1 for f in flags if f), sum(i for i, f in enumerate(flags) if f))
