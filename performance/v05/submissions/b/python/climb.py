def solve(s: str) -> str:
    heights = map(int, s.split())
    previous = next(heights)
    ascent = 0
    largest = -20001
    first = 0
    for i, height in enumerate(heights):
        change = height - previous
        previous = height
        if change > 0:
            ascent += change
        if change > largest:
            largest = change
            first = i
    return f"{ascent} {largest} {first}"
