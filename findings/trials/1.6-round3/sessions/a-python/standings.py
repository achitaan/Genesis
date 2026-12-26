import sys


def main():
    rows = [f for f in (l.split() for l in sys.stdin) if f]
    win, draw = int(rows[0][0]), int(rows[0][1])
    teams = {}  # team -> [won, drawn, lost, for, against, run, best]
    void = 0

    def record(team, gf, ga):
        t = teams.setdefault(team, [0] * 7)
        t[3] += gf
        t[4] += ga
        if gf > ga:
            t[0] += 1
            t[5] += 1
            t[6] = max(t[6], t[5])
        else:
            t[1 if gf == ga else 2] += 1
            t[5] = 0

    for home, hg, away, ag in rows[1:]:
        if home == away:
            void += 1
            continue
        hg, ag = int(hg), int(ag)
        record(home, hg, ag)
        record(away, ag, hg)

    table = []
    for name, (w, d, l, gf, ga, _, _) in teams.items():
        table.append((-(w * win + d * draw), ga - gf, -gf, name, w, d, l, ga))
    table.sort()
    for rank, (p, nd, nf, name, w, d, l, ga) in enumerate(table, 1):
        print(rank, name, w + d + l, w, d, l, -nf, ga, -nd, -p)
    print("void", void)
    best, name = min(((-t[6], n) for n, t in teams.items()), default=(0, "-"))
    if best == 0:
        name = "-"
    print("longest", name, -best)


main()
