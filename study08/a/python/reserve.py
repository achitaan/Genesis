def solve(s: str) -> str:
    balance = high = largest = day = 0
    for i, x in enumerate(map(int, s.split()), 1):
        balance += x
        high = max(high, balance)
        drawdown = high - balance
        if drawdown > largest:
            largest = drawdown
            day = i
    return f"{balance} {largest} {day}"
