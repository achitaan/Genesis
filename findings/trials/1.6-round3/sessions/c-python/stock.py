import sys
from collections import deque


def main():
    items = {}
    for line in sys.stdin.read().splitlines():
        f = line.split()
        if not f:
            continue
        op, name, qty, cents = f[0], f[1], int(f[2]), int(f[3])
        # lots, held, value, profit, rejected
        s = items.get(name)
        if s is None:
            s = items[name] = [deque(), 0, 0, 0, 0]
        lots = s[0]
        if op == "buy":
            lots.append([qty, cents])
            s[1] += qty
            s[2] += qty * cents
        elif qty > s[1]:
            s[4] += 1
        else:
            left, cost = qty, 0
            while left:
                lot = lots[0]
                n = min(left, lot[0])
                cost += n * lot[1]
                lot[0] -= n
                left -= n
                if not lot[0]:
                    lots.popleft()
            s[1] -= qty
            s[2] -= cost
            s[3] += qty * cents - cost
    out = []
    value = profit = 0
    for name in sorted(items):
        _, h, v, p, r = items[name]
        value += v
        profit += p
        out.append(f"{name} {h} {v} {p} {r}")
    out.append(f"total {value} {profit}")
    print("\n".join(out))


if __name__ == "__main__":
    main()
