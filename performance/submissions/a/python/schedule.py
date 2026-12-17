def solve(input: str) -> str:
    n, x = map(int, input.split())
    previous = best = (0, 0)
    for _ in range(n):
        x = (x * 16807) % 2147483647
        take = (previous[0] + x % 31, previous[1] + 1)
        previous, best = best, max(best, take)
    return f"{best[0]} {best[1]}"
