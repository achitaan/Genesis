def solve(s: str) -> str:
    balance = high = worst = day = 0
    for i, x in enumerate(map(int, s.split()), 1):
        balance += x
        high = max(high, balance)
        if high - balance > worst:
            worst = high - balance
            day = i
    return f"{balance} {worst} {day}"
