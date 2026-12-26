import sys

def main():
    lines = sys.stdin.read().splitlines()
    names = lines[0].split()
    # per worker: load, job count, last kind
    state = [[0, 0, None] for _ in names]
    for line in lines[1:]:
        p = line.split()
        if not p:
            continue
        job, cost, kind = p[0], int(p[1]), p[2]
        i = min(range(len(names)), key=lambda k: state[k][0])
        load, count, last = state[i]
        start = load + (50 if last is not None and last != kind else 0)
        state[i] = [start + cost, count + 1, kind]
        print(job, names[i], start)
    for name, (load, count, _) in zip(names, state):
        print(name, count, load)
    print("makespan", max(s[0] for s in state))

main()
