import sys

def main():
    lines = sys.stdin.read().splitlines()
    timeout = int(lines[0])
    users = {}
    for line in lines[1:]:
        p = line.split()
        if p:
            users.setdefault(p[0], []).append((int(p[1]), p[2]))
    for user in sorted(users):
        events = sorted(users[user], key=lambda e: e[0])
        sessions = []
        for t, page in events:
            if sessions and t - sessions[-1][1] <= timeout:
                sessions[-1][1] = t
            else:
                sessions.append([t, t, page])
        best = max(sessions, key=lambda s: s[1] - s[0])
        total = sum(s[1] - s[0] for s in sessions)
        print(user, len(sessions), len(events), total, best[1] - best[0], best[2])

main()
