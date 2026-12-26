import sys


def rows(s, skip=0):
    return [f for f in map(str.split, s.splitlines()[skip:]) if f]


def plan(s):
    workers, pause = map(int, s.splitlines()[0].split())
    jobs = {}
    for f in rows(s, 1):
        deps = {}
        for item in f[2:]:
            name, _, lag = item.partition("+")
            deps[name] = int(lag or 0)
        jobs[f[0]] = (int(f[1]), deps)
    order, left = [], set(jobs)
    while ready := sorted(j for j in left if jobs[j][1].keys() <= set(order)):
        order += ready
        left -= set(ready)
    weight = {}
    for j in reversed(order):
        weight[j] = jobs[j][0] + max((weight[k] for k in order if j in jobs[k][1]), default=0)
    end, free, t, out = {}, [0] * workers, 0, []
    waited = 0

    def due(j):
        return max((end[d] + lag for d, lag in jobs[j][1].items()), default=0) if jobs[j][1].keys() <= end.keys() else 10**18

    todo = sorted(order, key=lambda j: (-weight[j], j))
    while todo:
        for w in range(workers):
            j = next((j for j in todo if due(j) <= t), None)
            if free[w] <= t and j:
                todo.remove(j)
                waited += t - due(j)
                end[j] = t + jobs[j][0]
                free[w] = end[j] + pause
                out.append((t, end[j], w + 1, j))
        t = min((e for e in [*free, *map(due, todo)] if t < e < 10**18), default=t)
    m = max(end.values(), default=0)
    lines = [" ".join(map(str, r)) for r in sorted(out, key=lambda r: (r[0], r[2]))]
    lines += [f"blocked {j}" for j in sorted(left)]
    wait = waited // len(order) if order else 0
    return "\n".join(lines + [f"makespan {m} idle {workers * m - sum(jobs[j][0] for j in order)} wait {wait}"])


print(plan(sys.stdin.read()))
