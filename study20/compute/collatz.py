"""Longest Collatz chain below a limit."""
best = (0, 0)
for start in range(1, 200000):
    n, steps = start, 0
    for _ in range(1000):
        if n == 1:
            break
        n = n // 2 if n % 2 == 0 else 3 * n + 1
        steps += 1
    best = max(best, (steps, start))
print(best[1], best[0])
