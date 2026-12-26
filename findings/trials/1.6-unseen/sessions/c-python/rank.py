import sys


def main():
    lines = sys.stdin.read().splitlines()
    n = int(lines[0])
    best = {}
    attempts = {}
    for line in lines[1:]:
        p = line.split()
        if not p:
            continue
        name = p[0]
        cur = (-int(p[1]), int(p[2]))
        attempts[name] = attempts.get(name, 0) + 1
        if name not in best or cur < best[name]:
            best[name] = cur
    rank = 0
    prev = None
    for i, (key, name) in enumerate(sorted((v, k) for k, v in best.items()), 1):
        if key != prev:
            rank = i
            prev = key
        if rank > n:
            break
        print(rank, name, -key[0], key[1], attempts[name])


main()
