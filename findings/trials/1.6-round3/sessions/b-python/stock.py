import sys
from collections import deque


def main():
    items = {}  # item -> [lots, held, value, profit, rejected]
    for line in sys.stdin:
        f = line.split()
        if not f:
            continue
        op, name, qty, cents = f[0], f[1], int(f[2]), int(f[3])
        it = items.get(name)
        if it is None:
            it = items[name] = [deque(), 0, 0, 0, 0]
        lots = it[0]
        if op == "buy":
            lots.append([qty, cents])
            it[1] += qty
            it[2] += qty * cents
        elif qty > it[1]:
            it[4] += 1
        else:
            need, cost = qty, 0
            while need:
                lot = lots[0]
                n = min(need, lot[0])
                cost += n * lot[1]
                need -= n
                lot[0] -= n
                if not lot[0]:
                    lots.popleft()
            it[1] -= qty
            it[2] -= cost
            it[3] += qty * cents - cost
    for name in sorted(items):
        print(name, *items[name][1:])
    print("total", sum(i[2] for i in items.values()), sum(i[3] for i in items.values()))


main()
