import sys
from collections import deque


def main():
    items = {}  # item -> [lots, held, value, profit, rejected]
    for line in sys.stdin:
        f = line.split()
        if not f:
            continue
        op, item, qty, cents = f[0], f[1], int(f[2]), int(f[3])
        s = items.get(item)
        if s is None:
            s = items[item] = [deque(), 0, 0, 0, 0]
        if op == "buy":
            s[0].append([qty, cents])
            s[1] += qty
            s[2] += qty * cents
        elif qty > s[1]:
            s[4] += 1
        else:
            cost = 0
            left = qty
            lots = s[0]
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
    for item in sorted(items):
        print(item, *items[item][1:])
    print("total", sum(s[2] for s in items.values()),
          sum(s[3] for s in items.values()))


main()
