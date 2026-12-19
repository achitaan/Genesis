def solve(s: str) -> str:
    accepted = rejected = units_total = revenue = 0
    for line in s.split("\n"):
        if not line.strip():
            continue
        fields = [field.strip() for field in line.split(",")]
        if (len(fields) != 3 or not fields[0] or
                not all(v.isascii() and v.isdigit() for v in fields[1:])):
            rejected += 1
            continue
        units, price = map(int, fields[1:])
        if not (1 <= units <= 9999 and 0 <= price <= 9999):
            rejected += 1
            continue
        accepted += 1
        units_total += units
        revenue += units * price
    return f"{accepted} {rejected} {units_total} {revenue}"
