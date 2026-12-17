def solve(input: str) -> str:
    balances = {}
    rejected = 0
    for line in input.split("\n"):
        key, change = line.split(" ")
        balance = balances.get(key, 0)
        updated = balance + int(change)
        if updated < 0:
            rejected += 1
            updated = balance
        balances[key] = updated
    parts = [str(rejected)]
    parts.extend(f"{key}={balances[key]}" for key in sorted(balances))
    return " ".join(parts)
