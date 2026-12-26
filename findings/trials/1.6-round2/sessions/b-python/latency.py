import sys


def main():
    lines = sys.stdin.read().split("\n")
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
        entry = routes.setdefault(f[0], [0, []])
        entry[0] += status >= 500
        entry[1].append(ms)
    rows = []
    for route, (errors, values) in routes.items():
        values.sort()
        n = len(values)
        slow = sum(v >= threshold for v in values)
        p50 = values[(50 * n + 99) // 100 - 1]
        p95 = values[(95 * n + 99) // 100 - 1]
        rows.append((-p95, -n, route,
                     f"{route} {n} {errors} {slow} {p50} {p95} {values[-1]} {sum(values) // n}"))
    rows.sort()
    for row in rows:
        print(row[3])
    print(f"invalid {invalid}")


main()
