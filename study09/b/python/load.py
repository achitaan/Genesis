def solve(s: str) -> str:
    backlog = peak = above = 0
    for reading in map(int, s.split()):
        backlog = max(0, backlog + reading - 20)
        peak = max(peak, backlog)
        above += backlog > 1000
    return f"{backlog} {peak} {above}"
