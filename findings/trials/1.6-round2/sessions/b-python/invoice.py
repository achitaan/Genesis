import sys


def main():
    lines = sys.stdin.read().split("\n")
    free, ship = map(int, lines[0].split())
    customers = {}
    coupons = {}
    for line in lines[1:]:
        f = line.split()
        if not f:
            continue
        name = f[1]
        if f[0] == "coupon":
            coupons[name] = max(coupons.get(name, 0), int(f[2]))
        else:
            qty, cents, rate = int(f[2]), int(f[3]), int(f[4])
            net = qty * cents
            c = customers.setdefault(name, [0, 0, 0])
            c[0] += qty
            c[1] += net
            c[2] += (net * rate + 5000) // 10000
    rows = []
    for name, (items, subtotal, tax) in customers.items():
        discount = subtotal * coupons.get(name, 0) // 100
        shipping = 0 if subtotal - discount >= free else ship
        total = subtotal - discount + tax + shipping
        rows.append((-total, name, f"{name} {items} {subtotal} {discount} {tax} {shipping} {total}"))
    rows.sort()
    for row in rows:
        print(row[2])
    print(f"revenue {-sum(r[0] for r in rows)}")


main()
