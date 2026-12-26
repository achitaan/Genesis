import sys


def main():
    lines = sys.stdin.read().split('\n')
    fee = int(lines[0].strip())
    bal = {}
    lim = {}
    accepted = fees = 0
    err = dict.fromkeys(('exists', 'unknown', 'same', 'amount', 'limit'), 0)
    for line in lines[1:]:
        p = line.split()
        if not p:
            continue
        if p[0] == 'open':
            if p[1] in bal:
                err['exists'] += 1
                continue
            bal[p[1]] = 0
            lim[p[1]] = int(p[2])
        elif p[0] == 'deposit':
            a = int(p[2])
            if p[1] not in bal:
                err['unknown'] += 1
                continue
            if not 1 <= a <= 1000000:
                err['amount'] += 1
                continue
            bal[p[1]] += a
        else:
            f, t, a = p[1], p[2], int(p[3])
            if f not in bal or t not in bal:
                err['unknown'] += 1
                continue
            if f == t:
                err['same'] += 1
                continue
            if not 1 <= a <= 1000000:
                err['amount'] += 1
                continue
            if bal[f] - a - fee < -lim[f]:
                err['limit'] += 1
                continue
            bal[f] -= a + fee
            bal[t] += a
            fees += fee
        accepted += 1
    print(accepted, *err.values(), fees)
    for k in sorted(bal):
        print(k, bal[k], lim[k])


main()
