def solve(s: str) -> str:
    runs = longest = breaches = streak = 0
    for x in map(int, s.split()):
        if x > 250:
            breaches += 1
            streak += 1
            if streak == 3:
                runs += 1
            longest = max(longest, streak)
        else:
            streak = 0
    return f"{runs} {longest} {breaches}"
