def solve(s: str) -> str:
    total = fees = peak = 0
    previous = 0
    for x in map(int, s.split()):
        x = min(10000, max(0, x))
        peak = max(peak, x)
        if x > 500:
            total += 1400 + 5 * (x - 500)
            if previous <= 500:
                total += 17
                fees += 1
        elif x > 100:
            total += 200 + 3 * (x - 100)
        else:
            total += 2 * x
        previous = x
    return f"{total} {fees} {peak}"
