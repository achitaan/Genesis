import sys


def rows(s, skip=0):
    return [f for f in map(str.split, s.splitlines()[skip:]) if f]


def plan(s):
    workers, rest = map(int, s.splitlines()[0].split())
    jobs = {f[0]: (int(f[1]), {d: int(lag or 0) for d, _, lag in (x.partition("+") for x in f[2:])}) for f in rows(s, 1)}
    order, left = [], set(jobs)
    while ready := sorted(j for j in left if jobs[j][1].keys() <= set(order)):
        order += ready
        left -= set(ready)
    weight = {}
    for j in reversed(order):
        weight[j] = jobs[j][0] + max((weight[k] for k in order if j in jobs[k][1]), default=0)
    end, free, t, out, wait = {}, [0] * workers, 0, [], 0
    todo = sorted(order, key=lambda j: (-weight[j], j))

    def ready_at(j):
        if any(d not in end for d in jobs[j][1]):
            return 10**18
        return max((end[d] + lag for d, lag in jobs[j][1].items()), default=0)

    while todo:
        for w in range(workers):
            if free[w] > t:
                continue
            j = next((j for j in todo if ready_at(j) <= t), None)
            if j:
                todo.remove(j)
                wait += t - ready_at(j)
                end[j] = t + jobs[j][0]
                free[w] = end[j] + rest
                out.append((t, end[j], w + 1, j))
        t = min((e for e in free + [ready_at(j) for j in todo] if t < e < 10**18), default=t)
    m = max(end.values(), default=0)
    lines = [" ".join(map(str, r)) for r in sorted(out, key=lambda r: (r[0], r[2]))]
    lines += [f"blocked {j}" for j in sorted(left)]
    return "\n".join(lines + [f"makespan {m} idle {workers * m - sum(jobs[j][0] for j in order)} wait {wait // len(order) if order else 0}"])


print(plan(sys.stdin.read()))
