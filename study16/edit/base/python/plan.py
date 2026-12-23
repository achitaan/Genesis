import sys


def rows(s, skip=0):
    return [f for f in map(str.split, s.splitlines()[skip:]) if f]


def plan(s):
    workers = int(s.splitlines()[0])
    jobs = {f[0]: (int(f[1]), set(f[2:])) for f in rows(s, 1)}
    order, left = [], set(jobs)
    while ready := sorted(j for j in left if jobs[j][1] <= set(order)):
        order += ready
        left -= set(ready)
    weight = {}
    for j in reversed(order):
        weight[j] = jobs[j][0] + max((weight[k] for k in order if j in jobs[k][1]), default=0)
    end, free, t, out = {}, [0] * workers, 0, []
    todo = sorted(order, key=lambda j: (-weight[j], j))
    while todo:
        for w in range(workers):
            j = next((j for j in todo if all(end.get(d, 10**18) <= t for d in jobs[j][1])), None)
            if free[w] <= t and j:
                todo.remove(j)
                end[j] = free[w] = t + jobs[j][0]
                out.append((t, end[j], w + 1, j))
        t = min((e for e in end.values() if e > t), default=t)
    m = max(end.values(), default=0)
    lines = [" ".join(map(str, r)) for r in sorted(out, key=lambda r: (r[0], r[2]))]
    lines += [f"blocked {j}" for j in sorted(left)]
    return "\n".join(lines + [f"makespan {m} idle {workers * m - sum(jobs[j][0] for j in order)}"])


print(plan(sys.stdin.read()))
