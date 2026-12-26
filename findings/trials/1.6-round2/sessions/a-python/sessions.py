import sys


def main():
    lines = sys.stdin.read().splitlines()
    timeout = int(lines[0])
    users = {}
    for line in lines[1:]:
        f = line.split()
        if f:
            users.setdefault(f[0], []).append((int(f[1]), f[2]))
    for user in sorted(users):
        events = users[user]
        events.sort(key=lambda e: e[0])
        sessions = []  # [start, last, entry page]
        for t, page in events:
            if not sessions or t - sessions[-1][1] > timeout:
                sessions.append([t, t, page])
            else:
                sessions[-1][1] = t
        total = sum(s[1] - s[0] for s in sessions)
        best = max(sessions, key=lambda s: s[1] - s[0])  # first on ties
        print(user, len(sessions), len(events), total, best[1] - best[0], best[2])


main()
