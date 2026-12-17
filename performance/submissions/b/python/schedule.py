def solve(input: str) -> str:
    n, x = map(int, input.split())
    # Score = total * base + count, so any gain in total beats any count.
    base = n + 1
    two_back = previous = 0
    for _ in range(n):
        x = (x * 16807) % 2147483647
        take = two_back + (x % 31) * base + 1
        two_back, previous = previous, max(previous, take)
    total, count = divmod(previous, base)
    return f"{total} {count}"
