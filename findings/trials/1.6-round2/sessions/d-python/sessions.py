import sys

def main():
    lines = sys.stdin.read().split('\n')
    timeout = int(lines[0])
    users = {}
    for line in lines[1:]:
        p = line.split()
        if p:
            users.setdefault(p[0], []).append((int(p[1]), p[2]))
    for u in sorted(users):
        ev = sorted(users[u], key=lambda e: e[0])
        sessions = []  # [start, end, entry page]
        for t, page in ev:
            if not sessions or t - sessions[-1][1] > timeout:
                sessions.append([t, t, page])
            else:
                sessions[-1][1] = t
        best = max(sessions, key=lambda s: s[1] - s[0])
        print(u, len(sessions), len(ev), sum(s[1] - s[0] for s in sessions),
              best[1] - best[0], best[2])

main()
