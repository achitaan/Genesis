import sys
from collections import deque

L = [f for f in (x.split() for x in sys.stdin.read().split("\n")) if f]
cap, hold = int(L[0][0]), int(L[0][1])
free = cap
held = {}  # user -> (n, grant seq)
paid = {}
wait = {}  # insertion ordered
exp = deque()  # (time, user, seq); HOLD is constant so grants are in expiry order
seq = 0


def grant(t, u, n):
    global free, seq
    seq += 1
    free -= n
    held[u] = (n, seq)
    exp.append((t + hold, u, seq))
    print(t, u, "held", n)


def serve(t):
    while wait:
        u = next(iter(wait))
        if wait[u] > free:
            break
        grant(t, u, wait.pop(u))


for f in L[1:]:
    t, cmd, u = int(f[0]), f[1], f[2]
    while exp and exp[0][0] <= t:
        e, x, s = exp.popleft()
        if x in held and held[x][1] == s:
            free += held.pop(x)[0]
            print(e, x, "expired")
            serve(e)
    if cmd == "hold":
        n = int(f[3])
        if u in held or u in paid or u in wait or n > cap:
            print(t, u, "denied")
        elif not wait and n <= free:
            grant(t, u, n)
        else:
            wait[u] = n
            print(t, u, "waiting")
    elif cmd == "pay":
        if u in held:
            paid[u] = held.pop(u)[0]
            print(t, u, "paid", paid[u])
        else:
            print(t, u, "denied")
    else:
        if u in held:
            free += held.pop(u)[0]
        elif u in paid:
            free += paid.pop(u)
        elif u in wait:
            del wait[u]
        else:
            print(t, u, "denied")
            continue
        print(t, u, "cancelled")
        serve(t)
print(f"free {free} held {sum(v[0] for v in held.values())} "
      f"paid {sum(paid.values())} waiting {len(wait)}")
