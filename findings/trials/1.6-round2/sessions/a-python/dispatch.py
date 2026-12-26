import sys


def main():
    lines = sys.stdin.read().splitlines()
    workers = lines[0].split()
    n = len(workers)
    loads = [0] * n
    jobs = [0] * n
    kinds = [None] * n
    for line in lines[1:]:
        f = line.split()
        if not f:
            continue
        job, cost, kind = f
        w = loads.index(min(loads))
        start = loads[w]
        if kinds[w] is not None and kinds[w] != kind:
            start += 50
        loads[w] = start + int(cost)
        jobs[w] += 1
        kinds[w] = kind
        print(job, workers[w], start)
    for row in zip(workers, jobs, loads):
        print(*row)
    print("makespan", max(loads))


main()
