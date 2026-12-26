import sys

L = [f for f in (x.split() for x in sys.stdin.read().split("\n")) if f]
workers = int(L[0][0])
jobs = {f[0]: (int(f[1]), set(f[2:])) for f in L[1:]}
order = []
run = set()
while True:
    new = [j for j, (_, d) in jobs.items() if j not in run and d <= run]
    if not new:
        break
    order += new
    run.update(new)
weight = {}
below = dict.fromkeys(order, 0)
for j in reversed(order):
    weight[j] = jobs[j][0] + below[j]
    for d in jobs[j][1]:
        below[d] = max(below[d], weight[j])
pending = sorted(order, key=lambda j: (-weight[j], j))
free = set(range(1, workers + 1))
busy = []
done = set()
t = 0
rows = []
while pending or busy:
    for j in [j for j in pending if jobs[j][1] <= done][:len(free)]:
        w = min(free)
        free.remove(w)
        pending.remove(j)
        busy.append((t + jobs[j][0], w, j))
        rows.append((t, w, t + jobs[j][0], j))
    t = min(busy)[0]
    for b in [b for b in busy if b[0] == t]:
        busy.remove(b)
        free.add(b[1])
        done.add(b[2])
for s, w, e, j in sorted(rows):
    print(s, e, w, j)
for j in sorted(set(jobs) - run):
    print("blocked", j)
m = max((r[2] for r in rows), default=0)
print(f"makespan {m} idle {workers * m - sum(jobs[j][0] for j in order)}")
