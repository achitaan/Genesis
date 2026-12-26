import sys

def main():
    lines = sys.stdin.read().split('\n')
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
    for route, reqs in routes.items():
        v = sorted(m for m, _ in reqs)
        n = len(v)
        p50 = v[(50 * n + 99) // 100 - 1]
        p95 = v[(95 * n + 99) // 100 - 1]
        errors = sum(s >= 500 for _, s in reqs)
        slow = sum(m >= threshold for m in v)
        rows.append((route, n, errors, slow, p50, p95, v[-1], sum(v) // n))
    rows.sort(key=lambda r: (-r[5], -r[1], r[0]))
    for r in rows:
        print(*r)
    print('invalid', invalid)

main()
