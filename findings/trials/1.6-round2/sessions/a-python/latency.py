import sys


def main():
    lines = sys.stdin.read().splitlines()
    threshold = int(lines[0])
    routes = {}
    invalid = 0
    for line in lines[1:]:
        f = line.split()
        if not f:
            continue
        status, ms = int(f[1]), int(f[2])
        if not 100 <= status <= 599 or ms > 600000:
            invalid += 1
            continue
        r = routes.setdefault(f[0], [0, []])
        r[0] += status >= 500
        r[1].append(ms)
    rows = []
    for route, (errors, v) in routes.items():
        v.sort()
        n = len(v)
        p50 = v[(50 * n + 99) // 100 - 1]
        p95 = v[(95 * n + 99) // 100 - 1]
        slow = sum(x >= threshold for x in v)
        rows.append((route, n, errors, slow, p50, p95, v[-1], sum(v) // n))
    rows.sort(key=lambda r: (-r[5], -r[1], r[0]))
    for r in rows:
        print(*r)
    print("invalid", invalid)


main()
