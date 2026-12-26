import sys


def main():
    lines = sys.stdin.read().split("\n")
    timeout = int(lines[0])
    users = {}
    for line in lines[1:]:
        f = line.split()
        if f:
            users.setdefault(f[0], []).append((int(f[1]), f[2]))
    out = []
    for user in sorted(users):
        events = users[user]
        events.sort(key=lambda e: e[0])
        sessions = []  # [start, end, entry page]
        for time, page in events:
            if not sessions or time - sessions[-1][1] > timeout:
                sessions.append([time, time, page])
            else:
                sessions[-1][1] = time
        total = sum(s[1] - s[0] for s in sessions)
        best = max(sessions, key=lambda s: s[1] - s[0])  # first on ties
        out.append(f"{user} {len(sessions)} {len(events)} {total} {best[1] - best[0]} {best[2]}")
    if out:
        print("\n".join(out))


main()
