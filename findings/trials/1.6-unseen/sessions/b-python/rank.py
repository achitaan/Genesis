import sys


def main():
    lines = sys.stdin.read().split("\n")
    n = int(lines[0])
    best = {}
    attempts = {}
    for line in lines[1:]:
        p = line.split()
        if not p:
            continue
        key = (-int(p[1]), int(p[2]))
        attempts[p[0]] = attempts.get(p[0], 0) + 1
        if p[0] not in best or key < best[p[0]]:
            best[p[0]] = key
    prev = None
    rank = 0
    for i, (key, player) in enumerate(sorted((k, p) for p, k in best.items()), 1):
        if key != prev:
            rank = i
            prev = key
        if rank > n:
            break
        print(rank, player, -key[0], key[1], attempts[player])


main()
