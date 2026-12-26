import sys

rows = [l.split() for l in sys.stdin.read().split("\n") if l.strip()]
workers = int(rows[0][0])
dur = {r[0]: int(r[1]) for r in rows[1:]}
deps = {r[0]: set(r[2:]) for r in rows[1:]}

order, ok = [], set()
while True:
    new = [j for j in deps if j not in ok and deps[j] <= ok]
    if not new:
        break
    order += new
    ok.update(new)

best = dict.fromkeys(order, 0)
weight = {}
for j in reversed(order):  # dependents always come later in order
    weight[j] = dur[j] + best[j]
    for d in deps[j]:
        best[d] = max(best[d], weight[j])

pending = sorted(order, key=lambda j: (-weight[j], j))
idle = list(range(1, workers + 1))
running, done, out = [], set(), []
t = last = 0
while pending or running:
    for r in [r for r in running if r[0] <= t]:
        running.remove(r)
        done.add(r[2])
        idle.append(r[1])
    idle.sort()
    for j in [j for j in pending if deps[j] <= done][:len(idle)]:
        w = idle.pop(0)
        pending.remove(j)
        end = t + dur[j]
        running.append((end, w, j))
        out.append((t, w, end, j))
        last = max(last, end)
    if running:
        t = min(r[0] for r in running)
for s, w, e, j in sorted(out):
    print(s, e, w, j)
for j in sorted(set(deps) - ok):
    print("blocked", j)
print(f"makespan {last} idle {workers * last - sum(dur[j] for j in order)}")
