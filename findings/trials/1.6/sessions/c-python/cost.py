import sys


def charge(cpu, mem, sec):
    n = (504576 * max(cpu, 125) + 83375 * max(mem, 128)) * sec
    return (n + 12799999) // 12800000


def main():
    out = []
    for line in sys.stdin.read().split('\n'):
        f = line.split()
        if not f:
            continue
        c, m, e, b, a = map(int, f)
        if not (1 <= c <= 64000 and 1 <= m <= 262144 and 1 <= e <= 86400
                and 0 <= b <= 86400 and 1 <= a <= 10):
            out.append('invalid_cost_input')
            continue
        short = charge(c, m, 300)
        v = [charge(c, m, e), short, short, charge(250, 1024, e + b + 720),
             charge(2000, 4096, b), 1620]
        total = sum(v)
        v += [total, total * a]
        out.append(' '.join(map(str, v)))
    if out:
        print('\n'.join(out))


if __name__ == '__main__':
    main()
