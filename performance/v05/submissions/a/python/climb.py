def solve(s: str) -> str:
    heights = map(int, s.split())
    prev = next(heights)
    gain = first = 0
    best = -20000
    for i, height in enumerate(heights):
        delta = height - prev
        prev = height
        if delta > 0:
            gain += delta
        if delta > best:
            best, first = delta, i
    return f"{gain} {best} {first}"
