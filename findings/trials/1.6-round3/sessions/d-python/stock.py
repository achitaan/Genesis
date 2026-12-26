import sys
from collections import deque


def main():
    items = {}
    for line in sys.stdin.read().split('\n'):
        p = line.split()
        if not p:
            continue
        op, name, qty, cents = p[0], p[1], int(p[2]), int(p[3])
        # lots, held, value, profit, rejected
        s = items.get(name)
        if s is None:
            s = items[name] = [deque(), 0, 0, 0, 0]
        lots = s[0]
        if op == 'buy':
            lots.append([qty, cents])
            s[1] += qty
            s[2] += qty * cents
        elif qty > s[1]:
            s[4] += 1
        else:
            s[1] -= qty
            cost = 0
            left = qty
            while left:
                lot = lots[0]
                n = min(left, lot[0])
                cost += n * lot[1]
                lot[0] -= n
                left -= n
                if not lot[0]:
                    lots.popleft()
            s[2] -= cost
            s[3] += qty * cents - cost
    value = profit = 0
    for name in sorted(items):
        _, h, v, pr, r = items[name]
        print(name, h, v, pr, r)
        value += v
        profit += pr
    print('total', value, profit)


if __name__ == '__main__':
    main()
