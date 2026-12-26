import sys

def main():
    lines = [l.split() for l in sys.stdin.read().split('\n')]
    lines = [l for l in lines if l]
    if not lines:
        return
    workers = int(lines[0][0])
    dur = {}
    deps = {}
    for f in lines[1:]:
        dur[f[0]] = int(f[1])
        deps[f[0]] = set(f[2:])
    order = []
    ok = set()
    changed = True
    while changed:
        changed = False
        for j in dur:
            if j not in ok and deps[j] <= ok:
                ok.add(j)
                order.append(j)
                changed = True
    weight = {}
    best = {j: 0 for j in ok}
    for j in reversed(order):
        weight[j] = dur[j] + best[j]
        for d in deps[j]:
            best[d] = max(best[d], weight[j])
    pending = set(ok)
    done = set()
    busy = {}  # worker -> (end, job)
    t = makespan = 0
    while pending or busy:
        for w, (end, j) in list(busy.items()):
            if end <= t:
                done.add(j)
                del busy[w]
        ready = sorted((j for j in pending if deps[j] <= done), key=lambda j: (-weight[j], j))
        free = [w for w in range(1, workers + 1) if w not in busy]
        for w, j in zip(free, ready):
            pending.remove(j)
            end = t + dur[j]
            busy[w] = (end, j)
            makespan = max(makespan, end)
            print(t, end, w, j)
        if busy:
            t = min(e for e, _ in busy.values())
    for j in sorted(set(dur) - ok):
        print('blocked', j)
    print('makespan %d idle %d' % (makespan, workers * makespan - sum(dur[j] for j in ok)))

main()
