import sys


def charge(cpu, memory, seconds):
    rate = 504576 * max(cpu, 125) + 83375 * max(memory, 128)
    return (rate * seconds + 12799999) // 12800000


def main():
    out = []
    for line in sys.stdin:
        fields = line.split()
        if not fields:
            continue
        c, m, ev, bu, attempts = map(int, fields)
        if not (1 <= c <= 64000 and 1 <= m <= 262144 and 1 <= ev <= 86400
                and 0 <= bu <= 86400 and 1 <= attempts <= 10):
            out.append("invalid_cost_input")
            continue
        setup = charge(c, m, 300)
        parts = [charge(c, m, ev), setup, setup,
                 charge(250, 1024, ev + bu + 720),
                 charge(2000, 4096, bu), 1620]
        total = sum(parts)
        out.append(" ".join(map(str, parts + [total, total * attempts])))
    if out:
        print("\n".join(out))


main()
