def solve(s: str) -> str:
    values = map(int, s.split())
    prev = next(values)
    size = 1
    runs = []
    for x in values:
        if x == prev:
            size += 1
        else:
            runs.append(str(size))
            prev = x
            size = 1
    runs.append(str(size))
    return ' '.join(runs)
