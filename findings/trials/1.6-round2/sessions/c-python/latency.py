import sys

def main():
    lines = sys.stdin.read().splitlines()
    threshold = int(lines[0])
    routes = {}
    invalid = 0
    for line in lines[1:]:
        p = line.split()
        if not p:
            continue
        status, ms = int(p[1]), int(p[2])
        if not 100 <= status <= 599 or ms > 600000:
            invalid += 1
            continue
        routes.setdefault(p[0], []).append((ms, status))
    rows = []
    for route, values in routes.items():
        times = sorted(v[0] for v in values)
        n = len(times)
        p50 = times[(50 * n + 99) // 100 - 1]
        p95 = times[(95 * n + 99) // 100 - 1]
        errors = sum(v[1] >= 500 for v in values)
        slow = sum(t >= threshold for t in times)
        rows.append((route, n, errors, slow, p50, p95, times[-1], sum(times) // n))
    rows.sort(key=lambda r: (-r[5], -r[1], r[0]))
    for row in rows:
        print(*row)
    print("invalid", invalid)

main()
