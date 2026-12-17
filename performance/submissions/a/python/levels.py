def solve(input: str) -> str:
    numbers = map(int, input.split())
    threshold = next(numbers)
    start = -1
    longest = current = excess = 0
    for index, value in enumerate(numbers):
        if value <= threshold:
            current = 0
            continue
        excess += value - threshold
        current += 1
        if current > longest:
            longest = current
            start = index + 1 - current
    return f"{start} {longest} {excess}"
