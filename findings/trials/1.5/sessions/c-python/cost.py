import sys


def charge(c, m, s):
    n = (504576 * max(c, 125) + 83375 * max(m, 128)) * s
    return (n + 12800000 - 1) // 12800000


def main():
    out = []
    for line in sys.stdin.read().splitlines():
        if not line.strip():
            continue
        c, m, e, b, a = map(int, line.split())
        if not (1 <= c <= 64000 and 1 <= m <= 262144 and 1 <= e <= 86400
                and 0 <= b <= 86400 and 1 <= a <= 10):
            out.append("invalid_cost_input")
            continue
        parts = [charge(c, m, e), charge(c, m, 300), charge(c, m, 300),
                 charge(250, 1024, e + b + 720), charge(2000, 4096, b), 1620]
        total = sum(parts)
        out.append(" ".join(map(str, parts + [total, total * a])))
    if out:
        print("\n".join(out))


if __name__ == "__main__":
    main()
