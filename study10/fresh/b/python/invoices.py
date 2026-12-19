def solve(s: str) -> str:
    accepted = rejected = units = revenue = 0
    for line in s.split("\n"):
        if not line.strip():
            continue
        fields = [field.strip() for field in line.split(",")]
        if len(fields) != 3 or not fields[0] or not all(
            value.isascii() and value.isdigit() for value in fields[1:]
        ):
            rejected += 1
            continue
        quantity, price = map(int, fields[1:])
        if not (1 <= quantity <= 9999 and 0 <= price <= 9999):
            rejected += 1
            continue
        accepted += 1
        units += quantity
        revenue += quantity * price
    return f"{accepted} {rejected} {units} {revenue}"
