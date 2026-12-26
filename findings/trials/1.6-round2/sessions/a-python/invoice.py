import sys


def main():
    lines = sys.stdin.read().splitlines()
    free, ship = map(int, lines[0].split())
    customers = {}
    coupons = {}
    for line in lines[1:]:
        f = line.split()
        if not f:
            continue
        if f[0] == "item":
            qty, cents, rate = map(int, f[2:5])
            net = qty * cents
            c = customers.setdefault(f[1], [0, 0, 0])
            c[0] += qty
            c[1] += net
            c[2] += (net * rate + 5000) // 10000
        else:
            coupons[f[1]] = max(coupons.get(f[1], 0), int(f[2]))
    rows = []
    for name, (items, subtotal, tax) in customers.items():
        discount = subtotal * coupons.get(name, 0) // 100
        shipping = 0 if subtotal - discount >= free else ship
        total = subtotal - discount + tax + shipping
        rows.append((name, items, subtotal, discount, tax, shipping, total))
    rows.sort(key=lambda r: (-r[6], r[0]))
    for r in rows:
        print(*r)
    print("revenue", sum(r[6] for r in rows))


main()
