import sys


def charge(cpu, memory, seconds):
    numerator = (504576 * max(cpu, 125) + 83375 * max(memory, 128)) * seconds
    return (numerator + 12799999) // 12800000


def main():
    out = []
    for line in sys.stdin.read().split("\n"):
        fields = line.split()
        if not fields:
            continue
        c, m, e, b, a = map(int, fields)
        if not (1 <= c <= 64000 and 1 <= m <= 262144 and 1 <= e <= 86400
                and 0 <= b <= 86400 and 1 <= a <= 10):
            out.append("invalid_cost_input")
            continue
        values = [charge(c, m, e), charge(c, m, 300), charge(c, m, 300),
                  charge(250, 1024, e + b + 720), charge(2000, 4096, b), 1620]
        total = sum(values)
        values += [total, total * a]
        out.append(" ".join(map(str, values)))
    print("\n".join(out))


if __name__ == "__main__":
    main()
