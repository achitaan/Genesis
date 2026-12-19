def solve(s: str) -> str:
    stock = 200
    discarded = unmet = 0
    for x in map(int, s.split()):
        stock += x
        if stock > 1000:
            discarded += stock - 1000
            stock = 1000
        elif stock < 0:
            unmet -= stock
            stock = 0
    return f"{stock} {discarded} {unmet}"
