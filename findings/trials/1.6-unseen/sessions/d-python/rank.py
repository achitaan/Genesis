import sys


def main():
    lines = sys.stdin.read().split('\n')
    n = int(lines[0].strip())
    best = {}
    count = {}
    for line in lines[1:]:
        p = line.split()
        if not p:
            continue
        name = p[0]
        key = (-int(p[1]), int(p[2]))
        count[name] = count.get(name, 0) + 1
        if name not in best or key < best[name]:
            best[name] = key
    rank = 0
    prev = None
    for i, (key, name) in enumerate(sorted((k, p) for p, k in best.items()), 1):
        if key != prev:
            rank = i
            prev = key
        if rank > n:
            break
        print(rank, name, -key[0], key[1], count[name])


main()
