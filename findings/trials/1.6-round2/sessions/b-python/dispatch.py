import sys


def main():
    lines = sys.stdin.read().split("\n")
    workers = lines[0].split()
    n = len(workers)
    loads = [0] * n
    counts = [0] * n
    last = [None] * n
    out = []
    for line in lines[1:]:
        f = line.split()
        if not f:
            continue
        job, cost, kind = f[0], int(f[1]), f[2]
        w = loads.index(min(loads))
        start = loads[w]
        if last[w] is not None and last[w] != kind:
            start += 50
        loads[w] = start + cost
        counts[w] += 1
        last[w] = kind
        out.append(f"{job} {workers[w]} {start}")
    for w in range(n):
        out.append(f"{workers[w]} {counts[w]} {loads[w]}")
    out.append(f"makespan {max(loads)}")
    print("\n".join(out))


main()
