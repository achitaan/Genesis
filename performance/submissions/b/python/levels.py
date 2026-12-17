def solve(input: str) -> str:
    numbers = map(int, input.split())
    threshold = next(numbers)
    start = -1
    longest = current = excess = 0
    for i, value in enumerate(numbers):
        if value > threshold:
            excess += value - threshold
            current += 1
            if current > longest:
                longest = current
                start = i + 1 - current
        else:
            current = 0
    return f"{start} {longest} {excess}"
