def solve(input: str) -> str:
    balances = {}
    rejected = 0
    for line in input.splitlines():
        key, change = line.split()
        balance = balances.setdefault(key, 0) + int(change)
        if balance < 0:
            rejected += 1
        else:
            balances[key] = balance
    parts = [str(rejected)]
    parts.extend(f"{key}={balances[key]}" for key in sorted(balances))
    return " ".join(parts)
