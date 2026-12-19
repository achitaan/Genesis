def solve(s: str) -> str:
    changes = map(int, s.split())
    total = lowest = next(changes)
    first = 0
    for i, change in enumerate(changes, 1):
        total += change
        if total < lowest:
            lowest = total
            first = i
    return f"{total} {lowest} {first}"
