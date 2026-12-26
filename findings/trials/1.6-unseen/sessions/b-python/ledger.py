import sys


def main():
    lines = sys.stdin.read().split("\n")
    fee = int(lines[0])
    acc = {}
    n = dict.fromkeys(("accepted", "exists", "unknown", "same", "amount", "limit"), 0)
    fees = 0
    for line in lines[1:]:
        p = line.split()
        if not p:
            continue
        r = "accepted"
        if p[0] == "open":
            if p[1] in acc:
                r = "exists"
            else:
                acc[p[1]] = [0, int(p[2])]
        elif p[0] == "deposit":
            a = int(p[2])
            if p[1] not in acc:
                r = "unknown"
            elif not 1 <= a <= 1000000:
                r = "amount"
            else:
                acc[p[1]][0] += a
        else:
            a = int(p[3])
            if p[1] not in acc or p[2] not in acc:
                r = "unknown"
            elif p[1] == p[2]:
                r = "same"
            elif not 1 <= a <= 1000000:
                r = "amount"
            else:
                src = acc[p[1]]
                if src[0] - a - fee < -src[1]:
                    r = "limit"
                else:
                    src[0] -= a + fee
                    acc[p[2]][0] += a
                    fees += fee
        n[r] += 1
    print(*n.values(), fees)
    for k in sorted(acc):
        print(k, *acc[k])


main()
