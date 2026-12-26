import sys


def main():
    lines = sys.stdin.read().splitlines()
    fee = int(lines[0])
    bal = {}
    lim = {}
    count = dict.fromkeys(("accepted", "exists", "unknown", "same", "amount", "limit"), 0)
    fees = 0
    for line in lines[1:]:
        p = line.split()
        if not p:
            continue
        result = "accepted"
        if p[0] == "open":
            if p[1] in bal:
                result = "exists"
            else:
                bal[p[1]] = 0
                lim[p[1]] = int(p[2])
        elif p[0] == "deposit":
            amount = int(p[2])
            if p[1] not in bal:
                result = "unknown"
            elif not 1 <= amount <= 1000000:
                result = "amount"
            else:
                bal[p[1]] += amount
        else:
            src, dst, amount = p[1], p[2], int(p[3])
            if src not in bal or dst not in bal:
                result = "unknown"
            elif src == dst:
                result = "same"
            elif not 1 <= amount <= 1000000:
                result = "amount"
            elif bal[src] - amount - fee < -lim[src]:
                result = "limit"
            else:
                bal[src] -= amount + fee
                bal[dst] += amount
                fees += fee
        count[result] += 1
    print(*count.values(), fees)
    for k in sorted(bal):
        print(k, bal[k], lim[k])


main()
