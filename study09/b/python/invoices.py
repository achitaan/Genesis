def solve(s: str) -> str:
    accepted = rejected = total_units = revenue = 0
    for line in s.split("\n"):
        if not line.strip():
            continue
        fields = [field.strip() for field in line.split(",")]
        if len(fields) != 3 or not fields[0] or not all(
            field.isascii() and field.isdigit() for field in fields[1:]
        ):
            rejected += 1
            continue
        units, price = map(int, fields[1:])
        if not (1 <= units <= 9999 and 0 <= price <= 9999):
            rejected += 1
            continue
        accepted += 1
        total_units += units
        revenue += units * price
    return f"{accepted} {rejected} {total_units} {revenue}"
