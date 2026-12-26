import sys
from collections import deque


def rows(s, skip=0):
    return [f for f in map(str.split, s.splitlines()[skip:]) if f]


def seats(s):
    cap, hold = map(int, s.splitlines()[0].split())
    free, state, size, queue, holds, serial, out = cap, {}, {}, deque(), {}, 0, []

    last, area = 0, 0

    def advance(t):
        nonlocal last, area
        area += (cap - free) * (t - last)
        last = t

    def grant(t, u):
        nonlocal free, serial
        free -= size[u]
        state[u] = "holding"
        serial += 1
        holds[u] = (t + hold, serial)
        out.append(f"{t} {u} held {size[u]}")

    def serve(t):
        while queue and size[queue[0]] <= free:
            grant(t, queue.popleft())

    for f in rows(s, 1):
        t, op, u = int(f[0]), f[1], f[2]
        while holds and min(holds.values())[0] <= t:
            (end, _), w = min((v, k) for k, v in holds.items())
            advance(end)
            del holds[w]
            state[w] = "idle"
            free += size[w]
            out.append(f"{end} {w} expired")
            serve(end)
        advance(t)
        now = state.get(u, "idle")
        if op == "hold":
            n = int(f[3])
            if now != "idle" or n > cap:
                out.append(f"{t} {u} denied")
                continue
            size[u] = n
            if not queue and n <= free:
                grant(t, u)
            else:
                queue.append(u)
                state[u] = "waiting"
                out.append(f"{t} {u} waiting")
        elif op == "extend" and now == "holding":
            serial += 1
            holds[u] = (t + hold, serial)
            out.append(f"{t} {u} extended")
        elif op == "release" and now in ("holding", "paid") and int(f[3]) < size[u]:
            k = int(f[3])
            size[u] -= k
            free += k
            out.append(f"{t} {u} released {k}")
            serve(t)
        elif op == "pay" and now == "holding":
            del holds[u]
            state[u] = "paid"
            out.append(f"{t} {u} paid {size[u]}")
        elif op == "cancel" and now != "idle":
            if now == "waiting":
                queue.remove(u)
            else:
                holds.pop(u, None)
                free += size[u]
            state[u] = "idle"
            out.append(f"{t} {u} cancelled")
            serve(t)
        else:
            out.append(f"{t} {u} denied")
    held, paid = (sum(size[u] for u in state if state[u] == k) for k in ("holding", "paid"))
    use = 100 * area // (cap * last) if last else 0
    return "\n".join(out + [f"free {free} held {held} paid {paid} waiting {len(queue)} use {use}"])


print(seats(sys.stdin.read()))
