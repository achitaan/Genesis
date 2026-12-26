import sys
from collections import deque

rows = [l.split() for l in sys.stdin.read().split("\n") if l.strip()]
cap, hold = int(rows[0][0]), int(rows[0][1])
free = cap
held = {}  # user -> (seats, expiry); insertion order = grant order = expiry order
paid = {}
wait = deque()  # (user, seats)
out = []


def grant(t, u, n):
    global free
    free -= n
    held[u] = (n, t + hold)
    out.append(f"{t} {u} held {n}")


def serve(t):
    while wait and wait[0][1] <= free:
        grant(t, *wait.popleft())


for r in rows[1:]:
    t, cmd, u = int(r[0]), r[1], r[2]
    while held:
        x = next(iter(held))
        n, exp = held[x]
        if exp > t:
            break
        del held[x]
        free += n
        out.append(f"{exp} {x} expired")
        serve(exp)
    waiting = any(w[0] == u for w in wait)
    if cmd == "hold":
        n = int(r[3])
        if u in held or u in paid or waiting or n > cap:
            out.append(f"{t} {u} denied")
        elif not wait and n <= free:
            grant(t, u, n)
        else:
            wait.append((u, n))
            out.append(f"{t} {u} waiting")
    elif cmd == "pay":
        if u in held:
            paid[u] = held.pop(u)[0]
            out.append(f"{t} {u} paid {paid[u]}")
        else:
            out.append(f"{t} {u} denied")
    else:
        if u in held:
            free += held.pop(u)[0]
        elif u in paid:
            free += paid.pop(u)
        elif waiting:
            wait = deque(w for w in wait if w[0] != u)
        else:
            out.append(f"{t} {u} denied")
            continue
        out.append(f"{t} {u} cancelled")
        serve(t)
h = sum(n for n, _ in held.values())
out.append(f"free {free} held {h} paid {sum(paid.values())} waiting {len(wait)}")
print("\n".join(out))
