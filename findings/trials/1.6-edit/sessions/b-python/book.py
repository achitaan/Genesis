import sys


def number(t, lo, hi):
    return int(t) if t.isdigit() and lo <= int(t) <= hi else None


def book(s):
    used, rest, out, volume, notional, fees = set(), {"buy": [], "sell": []}, [], 0, 0, 0
    lines = s.splitlines()
    rate = int(lines[0])
    for n, f in enumerate(map(str.split, lines[1:]), 2):
        if not f:
            continue
        if f[0] == "cancel":
            for side in rest.values():
                hit = next((o for o in side if o[1] == f[1]), None)
                if hit:
                    side.remove(hit)
                    out.append(f"cancelled {f[1]} {hit[2]}")
                    break
            else:
                out.append(f"unknown {f[1]}")
            continue
        price, qty = (number(f[k] if len(f) > k else "", 1, top) for k, top in ((2, 10**6), (3, 10**4)))
        if price is None or qty is None:
            out.append(f"bad {n}")
            continue
        if f[1] in used:
            out.append(f"duplicate {f[1]}")
            continue
        used.add(f[1])
        buying = f[0] == "buy"
        other = rest["sell" if buying else "buy"]
        if f[4:5] == ["fok"]:
            if sum(o[2] for o in other if (o[0] <= price if buying else o[0] >= price)) < qty:
                out.append(f"killed {f[1]}")
                continue
        while qty and other and (other[0][0] <= price if buying else other[0][0] >= price):
            o = other[0]
            k = min(qty, o[2])
            fee = min(k * o[0], (k * o[0] * rate + 9999) // 10000)
            fees += fee
            out.append(f"trade {f[1] if buying else o[1]} {o[1] if buying else f[1]} {o[0]} {k} {fee}")
            volume += k
            notional += k * o[0]
            qty -= k
            o[2] -= k
            if not o[2]:
                other.pop(0)
        if qty:
            mine = rest[f[0]]
            mine.append([price, f[1], qty])
            mine.sort(key=lambda o: -o[0] if buying else o[0])
    for side in ("buy", "sell"):
        out += [f"{side} {i} {p} {q}" for p, i, q in rest[side]]
    return "\n".join(out + [f"volume {volume} notional {notional} fees {fees} average {notional // volume if volume else 0}"])


print(book(sys.stdin.read()))
