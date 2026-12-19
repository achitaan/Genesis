def solve(s: str) -> str:
    runs = longest = breaches = length = 0
    for x in map(int, s.split()):
        if x > 250:
            breaches += 1
            length += 1
            if length == 3:
                runs += 1
            longest = max(longest, length)
        else:
            length = 0
    return f"{runs} {longest} {breaches}"
