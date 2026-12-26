import sys


def main():
    rows = [p for p in (l.split() for l in sys.stdin.read().split('\n')) if p]
    win, draw = int(rows[0][0]), int(rows[0][1])
    teams = {}
    void = 0
    for home, hg, away, ag in rows[1:]:
        if home == away:
            void += 1
            continue
        hg, ag = int(hg), int(ag)
        for name, f, a in ((home, hg, ag), (away, ag, hg)):
            # played, won, drawn, lost, for, against, streak, best
            t = teams.setdefault(name, [0] * 8)
            t[0] += 1
            t[4] += f
            t[5] += a
            if f > a:
                t[1] += 1
                t[6] += 1
                t[7] = max(t[6], t[7])
            else:
                t[2 if f == a else 3] += 1
                t[6] = 0

    def key(name):
        t = teams[name]
        return (-(t[1] * win + t[2] * draw), -(t[4] - t[5]), -t[4], name)

    for rank, name in enumerate(sorted(teams, key=key), 1):
        p, w, d, l, f, a = teams[name][:6]
        print(rank, name, p, w, d, l, f, a, f - a, w * win + d * draw)
    print('void', void)
    best = max((t[7] for t in teams.values()), default=0)
    if best:
        print('longest', min(n for n, t in teams.items() if t[7] == best), best)
    else:
        print('longest - 0')


if __name__ == '__main__':
    main()
