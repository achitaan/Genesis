import sys

def main():
    lines = sys.stdin.read().split('\n')
    free, ship = map(int, lines[0].split())
    bills = {}  # customer -> [items, subtotal, tax]
    coupons = {}
    for line in lines[1:]:
        p = line.split()
        if not p:
            continue
        c = p[1]
        if p[0] == 'coupon':
            coupons[c] = max(coupons.get(c, 0), int(p[2]))
        else:
            qty, cents, rate = map(int, p[2:5])
            net = qty * cents
            b = bills.setdefault(c, [0, 0, 0])
            b[0] += qty
            b[1] += net
            b[2] += (net * rate + 5000) // 10000
    rows = []
    for c, (items, sub, tax) in bills.items():
        disc = sub * coupons.get(c, 0) // 100
        s = 0 if sub - disc >= free else ship
        rows.append((c, items, sub, disc, tax, s, sub - disc + tax + s))
    rows.sort(key=lambda r: (-r[6], r[0]))
    for r in rows:
        print(*r)
    print('revenue', sum(r[6] for r in rows))

main()
