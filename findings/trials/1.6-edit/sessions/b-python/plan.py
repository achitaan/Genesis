import sys


def rows(s, skip=0):
    return [f for f in map(str.split, s.splitlines()[skip:]) if f]


def plan(s):
    workers, rest = map(int, s.splitlines()[0].split())
    jobs = {}
    for f in rows(s, 1):
        deps = {}
        for d in f[2:]:
            name, _, lag = d.partition("+")
            deps[name] = int(lag or 0)
        jobs[f[0]] = (int(f[1]), deps)
    order, left = [], set(jobs)
    while ready := sorted(j for j in left if jobs[j][1].keys() <= set(order)):
        order += ready
        left -= set(ready)
    weight = {}
    for j in reversed(order):
        weight[j] = jobs[j][0] + max((weight[k] for k in order if j in jobs[k][1]), default=0)
    end, free, t, out, wait = {}, [0] * workers, 0, [], 0
    ready_at = {j: 0 for j in order if not jobs[j][1]}
    todo = sorted(order, key=lambda j: (-weight[j], j))
    while todo:
        for w in range(workers):
            j = next((j for j in todo if ready_at.get(j, t + 1) <= t), None)
            if free[w] <= t and j:
                todo.remove(j)
                end[j] = t + jobs[j][0]
                free[w] = end[j] + rest
                wait += t - ready_at[j]
                for k in todo:
                    if j in jobs[k][1] and jobs[k][1].keys() <= end.keys():
                        ready_at[k] = max(end[d] + lag for d, lag in jobs[k][1].items())
                out.append((t, end[j], w + 1, j))
        t = min((e for e in [*free, *(ready_at[j] for j in todo if j in ready_at)] if e > t), default=t)
    m = max(end.values(), default=0)
    lines = [" ".join(map(str, r)) for r in sorted(out, key=lambda r: (r[0], r[2]))]
    lines += [f"blocked {j}" for j in sorted(left)]
    return "\n".join(lines + [f"makespan {m} idle {workers * m - sum(jobs[j][0] for j in order)} wait {wait // len(order) if order else 0}"])


print(plan(sys.stdin.read()))
