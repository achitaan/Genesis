import sys, heapq

def main():
    lines = [l.split() for l in sys.stdin.read().split('\n') if l.split()]
    workers = int(lines[0][0])
    dur = {}
    deps = {}
    for f in lines[1:]:
        dur[f[0]] = int(f[1])
        deps[f[0]] = set(f[2:])
    users = {j: [] for j in dur}
    need = {}
    for j, ds in deps.items():
        need[j] = len(ds)
        for d in ds:
            if d in users:
                users[d].append(j)
    order = [j for j in dur if not need[j]]
    left = dict(need)
    for j in order:
        for u in users[j]:
            left[u] -= 1
            if not left[u]:
                order.append(u)
    run = set(order)
    weight = {}
    for j in reversed(order):
        weight[j] = dur[j] + max((weight[u] for u in users[j] if u in run), default=0)
    ready = [(-weight[j], j) for j in order if not need[j]]
    heapq.heapify(ready)
    free = list(range(1, workers + 1))
    busy = []
    res = []
    t = end = 0
    while ready or busy:
        while ready and free:
            _, j = heapq.heappop(ready)
            w = heapq.heappop(free)
            e = t + dur[j]
            res.append((t, w, e, j))
            heapq.heappush(busy, (e, w, j))
            end = max(end, e)
        t = busy[0][0]
        while busy and busy[0][0] == t:
            _, w, j = heapq.heappop(busy)
            heapq.heappush(free, w)
            for u in users[j]:
                need[u] -= 1
                if not need[u] and u in run:
                    heapq.heappush(ready, (-weight[u], u))
    for s, w, e, j in sorted(res):
        print(s, e, w, j)
    for j in sorted(set(dur) - run):
        print('blocked', j)
    print(f'makespan {end} idle {workers * end - sum(dur[j] for j in run)}')

main()
