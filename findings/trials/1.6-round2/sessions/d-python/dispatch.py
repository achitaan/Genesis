import sys

def main():
    lines = sys.stdin.read().split('\n')
    workers = lines[0].split()
    n = len(workers)
    load = [0] * n
    count = [0] * n
    last = [None] * n
    for line in lines[1:]:
        p = line.split()
        if not p:
            continue
        job, cost, kind = p[0], int(p[1]), p[2]
        i = min(range(n), key=load.__getitem__)
        start = load[i]
        if last[i] is not None and last[i] != kind:
            start += 50
        load[i] = start + cost
        last[i] = kind
        count[i] += 1
        print(job, workers[i], start)
    for i in range(n):
        print(workers[i], count[i], load[i])
    print('makespan', max(load))

main()
