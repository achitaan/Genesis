def solve(s: str) -> str:
    backlog = peak = above = 0
    for reading in map(int, s.split()):
        backlog = max(0, backlog + reading - 20)
        if backlog > peak:
            peak = backlog
        if backlog > 1000:
            above += 1
    return f"{backlog} {peak} {above}"
