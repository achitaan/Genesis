import sys


def main():
    lines = sys.stdin.read().split("\n")
    fee = int(lines[0])
    bal = {}
    lim = {}
    n = dict.fromkeys(("accepted", "exists", "unknown", "same", "amount", "limit"), 0)
    fees = 0

    def apply(p):
        nonlocal fees
        if p[0] == "open":
            if p[1] in bal:
                return "exists"
            bal[p[1]] = 0
            lim[p[1]] = int(p[2])
            return "accepted"
        if any(a not in bal for a in p[1:-1]):
            return "unknown"
        if p[0] == "move" and p[1] == p[2]:
            return "same"
        amt = int(p[-1])
        if not 1 <= amt <= 1000000:
            return "amount"
        if p[0] == "move":
            left = bal[p[1]] - amt - fee
            if left < -lim[p[1]]:
                return "limit"
            bal[p[1]] = left
            bal[p[2]] += amt
            fees += fee
        else:
            bal[p[1]] += amt
        return "accepted"

    for line in lines[1:]:
        p = line.split()
        if p:
            n[apply(p)] += 1
    print(*n.values(), fees)
    for k in sorted(bal):
        print(k, bal[k], lim[k])


main()
