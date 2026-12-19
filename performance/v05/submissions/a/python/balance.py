def solve(s: str) -> str:
    changes = map(int, s.split())
    total = low = next(changes)
    first = 0
    for i, change in enumerate(changes, 1):
        total += change
        if total < low:
            low, first = total, i
    return f"{total} {low} {first}"
