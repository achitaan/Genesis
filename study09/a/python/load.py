def solve(s: str) -> str:
    backlog = highest = over = 0
    for token in s.split():
        backlog = max(0, backlog + int(token) - 20)
        highest = max(highest, backlog)
        over += backlog > 1000
    return f"{backlog} {highest} {over}"
