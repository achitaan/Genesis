import sys


def main():
    lines = sys.stdin.read().split("\n")
    n = int(lines[0])
    best = {}
    tries = {}
    for line in lines[1:]:
        p = line.split()
        if not p:
            continue
        a = (-int(p[1]), int(p[2]))
        who = p[0]
        tries[who] = tries.get(who, 0) + 1
        if who not in best or a < best[who]:
            best[who] = a
    prev = None
    rank = 0
    for i, (a, who) in enumerate(sorted((a, w) for w, a in best.items()), 1):
        if a != prev:
            rank = i
            prev = a
        if rank > n:
            break
        print(rank, who, -a[0], a[1], tries[who])


main()
