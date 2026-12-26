import sys


def num(s, hi):
    if not (s.isascii() and s.isdigit()):
        return None
    s = s.lstrip("0")
    if not s or len(s) > 9 or int(s) > hi:
        return None
    return int(s)


out = []
used = set()
book = {"buy": [], "sell": []}  # entries [key, arrival, id, price, qty], best first
vol = notional = 0
for ln, line in enumerate(sys.stdin.read().split("\n"), 1):
    f = line.split()
    if not f:
        continue
    if f[0] == "cancel":
        name = f[1] if len(f) > 1 else ""
        for side in book.values():
            hit = next((o for o in side if o[2] == name), None)
            if hit:
                side.remove(hit)
                out.append(f"cancelled {name} {hit[4]}")
                break
        else:
            out.append(f"unknown {name}")
        continue
    price = qty = None
    if len(f) == 4 and f[0] in book:
        price, qty = num(f[2], 1000000), num(f[3], 10000)
    if price is None or qty is None:
        out.append(f"bad {ln}")
        continue
    side, name = f[0], f[1]
    if name in used:
        out.append(f"duplicate {name}")
        continue
    used.add(name)
    buying = side == "buy"
    opp = book["sell" if buying else "buy"]
    while qty and opp:
        o = opp[0]
        if (o[3] > price) if buying else (o[3] < price):
            break
        q = min(qty, o[4])
        b, s = (name, o[2]) if buying else (o[2], name)
        out.append(f"trade {b} {s} {o[3]} {q}")
        vol += q
        notional += q * o[3]
        qty -= q
        o[4] -= q
        if not o[4]:
            opp.pop(0)
    if qty:
        book[side].append([-price if buying else price, ln, name, price, qty])
        book[side].sort()
for side in ("buy", "sell"):
    for o in book[side]:
        out.append(f"{side} {o[2]} {o[3]} {o[4]}")
out.append(f"volume {vol} notional {notional}")
print("\n".join(out))
