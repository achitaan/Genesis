import sys


def main():
    rows = [f for f in (l.split() for l in sys.stdin.read().splitlines()) if f]
    win, draw = int(rows[0][0]), int(rows[0][1])
    teams = {}
    # played, won, drawn, lost, for, against, streak, best
    void = 0
    for home, hg, away, ag in rows[1:]:
        if home == away:
            void += 1
            continue
        hg, ag = int(hg), int(ag)
        for name, f, a in ((home, hg, ag), (away, ag, hg)):
            s = teams.setdefault(name, [0] * 8)
            s[0] += 1
            s[4] += f
            s[5] += a
            if f > a:
                s[1] += 1
                s[6] += 1
                s[7] = max(s[7], s[6])
            else:
                s[2 if f == a else 3] += 1
                s[6] = 0

    def points(s):
        return s[1] * win + s[2] * draw

    order = sorted(teams, key=lambda t: (-points(teams[t]), teams[t][5] - teams[t][4], -teams[t][4], t))
    out = []
    for rank, t in enumerate(order, 1):
        s = teams[t]
        out.append(f"{rank} {t} {s[0]} {s[1]} {s[2]} {s[3]} {s[4]} {s[5]} {s[4] - s[5]} {points(s)}")
    out.append(f"void {void}")
    best = max((s[7] for s in teams.values()), default=0)
    if best:
        out.append(f"longest {min(t for t in teams if teams[t][7] == best)} {best}")
    else:
        out.append("longest - 0")
    print("\n".join(out))


if __name__ == "__main__":
    main()
