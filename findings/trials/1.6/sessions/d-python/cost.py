import sys


def charge(c, m, s):
    n = (504576 * max(c, 125) + 83375 * max(m, 128)) * s
    return (n + 12799999) // 12800000


def main():
    out = []
    for line in sys.stdin.read().splitlines():
        f = line.split()
        if not f:
            continue
        c, m, e, b, a = map(int, f)
        if not (1 <= c <= 64000 and 1 <= m <= 262144 and 1 <= e <= 86400
                and 0 <= b <= 86400 and 1 <= a <= 10):
            out.append("invalid_cost_input")
            continue
        v = [charge(c, m, e), charge(c, m, 300), charge(c, m, 300),
             charge(250, 1024, e + b + 720), charge(2000, 4096, b), 1620]
        total = sum(v)
        v += [total, total * a]
        out.append(" ".join(map(str, v)))
    if out:
        print("\n".join(out))


if __name__ == "__main__":
    main()
