import sys


def num(s, hi):
    if not (s.isascii() and s.isdigit()):
        return None
    s = s.lstrip("0")
    if not s or len(s) > 9 or int(s) > hi:
        return None
    return int(s)


out = []
rest = {}  # id -> [side, price, qty, seq]
used = set()
vol = notional = 0
for n, line in enumerate(sys.stdin.read().split("\n"), 1):
    f = line.split()
    if not f:
        continue
    if f[0] == "cancel":
        i = f[1] if len(f) > 1 else ""
        if i in rest:
            out.append(f"cancelled {i} {rest.pop(i)[2]}")
        else:
            out.append(f"unknown {i}")
        continue
    p = num(f[2], 1000000) if len(f) > 2 else None
    q = num(f[3], 10000) if len(f) > 3 else None
    if p is None or q is None:
        out.append(f"bad {n}")
        continue
    side, i = f[0], f[1]
    if i in used:
        out.append(f"duplicate {i}")
        continue
    used.add(i)
    sign = 1 if side == "buy" else -1
    cand = [(sign * o[1], o[3], k) for k, o in rest.items()
            if o[0] != side and sign * o[1] <= sign * p]
    cand.sort()
    for _, _, k in cand:
        if not q:
            break
        o = rest[k]
        t = min(q, o[2])
        b, s = (i, k) if side == "buy" else (k, i)
        out.append(f"trade {b} {s} {o[1]} {t}")
        vol += t
        notional += t * o[1]
        q -= t
        o[2] -= t
        if not o[2]:
            del rest[k]
    if q:
        rest[i] = [side, p, q, n]
for side, sign in (("buy", -1), ("sell", 1)):
    for k, o in sorted((x for x in rest.items() if x[1][0] == side),
                       key=lambda x: (sign * x[1][1], x[1][3])):
        out.append(f"{side} {k} {o[1]} {o[2]}")
out.append(f"volume {vol} notional {notional}")
print("\n".join(out))
