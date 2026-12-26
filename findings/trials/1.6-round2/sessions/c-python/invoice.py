import sys

def main():
    lines = sys.stdin.read().splitlines()
    free, ship = map(int, lines[0].split())
    customers = {}
    coupons = {}
    for line in lines[1:]:
        p = line.split()
        if not p:
            continue
        if p[0] == "coupon":
            coupons[p[1]] = max(coupons.get(p[1], 0), int(p[2]))
        else:
            qty, cents, tax = map(int, p[2:5])
            c = customers.setdefault(p[1], [0, 0, 0])
            net = qty * cents
            c[0] += qty
            c[1] += net
            c[2] += (net * tax + 5000) // 10000
    rows = []
    for name, (items, subtotal, tax) in customers.items():
        discount = subtotal * coupons.get(name, 0) // 100
        shipping = 0 if subtotal - discount >= free else ship
        total = subtotal - discount + tax + shipping
        rows.append((name, items, subtotal, discount, tax, shipping, total))
    rows.sort(key=lambda r: (-r[6], r[0]))
    for row in rows:
        print(*row)
    print("revenue", sum(r[6] for r in rows))

main()
