def solve(s: str) -> str:
    accepted = rejected = total = revenue = 0
    for line in s.split("\n"):
        if not line.strip():
            continue
        fields = line.split(",")
        if len(fields) == 3:
            account, units, price = map(str.strip, fields)
            if (account and units.isascii() and units.isdigit()
                    and price.isascii() and price.isdigit()):
                quantity, cost = int(units), int(price)
                if 1 <= quantity <= 9999 and 0 <= cost <= 9999:
                    accepted += 1
                    total += quantity
                    revenue += quantity * cost
                    continue
        rejected += 1
    return f"{accepted} {rejected} {total} {revenue}"
