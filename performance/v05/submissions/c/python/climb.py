def solve(s: str) -> str:
    heights = map(int, s.split())
    previous = next(heights)
    gain = index = 0
    largest = -20000
    for i, height in enumerate(heights):
        delta = height - previous
        previous = height
        if delta > 0:
            gain += delta
        if delta > largest:
            largest = delta
            index = i
    return f"{gain} {largest} {index}"
