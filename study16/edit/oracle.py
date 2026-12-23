"""Reference answers for the changed programs."""

from collections import deque


def rows(s, skip=0):
    return [f for f in map(str.split, s.splitlines()[skip:]) if f]


def number(t, lo, hi):
    return int(t) if t.isdigit() and lo <= int(t) <= hi else None


def book(s):
    used, rest, out, volume, notional, fees = set(), {"buy": [], "sell": []}, [], 0, 0, 0
    rate = int(s.splitlines()[0])
    for n, f in enumerate(map(str.split, s.splitlines()), 1):
        if not f or n == 1:
            continue
        if f[0] == "cancel":
            for side in rest.values():
                hit = next((o for o in side if o[1] == f[1]), None)
                if hit:
                    side.remove(hit)
                    out.append(f"cancelled {f[1]} {hit[2]}")
                    break
            else:
                out.append(f"unknown {f[1]}")
            continue
        price, qty = (number(f[k] if len(f) > k else "", 1, top) for k, top in ((2, 10**6), (3, 10**4)))
        if price is None or qty is None:
            out.append(f"bad {n}")
            continue
        if f[1] in used:
            out.append(f"duplicate {f[1]}")
            continue
        used.add(f[1])
        buying = f[0] == "buy"
        other = rest["sell" if buying else "buy"]
        if f[4:5] == ["fok"] and sum(o[2] for o in other if (o[0] <= price if buying else o[0] >= price)) < qty:
            out.append(f"killed {f[1]}")
            continue
        while qty and other and (other[0][0] <= price if buying else other[0][0] >= price):
            o = other[0]
            k = min(qty, o[2])
            fee = min(o[0] * k, (o[0] * k * rate + 9999) // 10000)
            fees += fee
            out.append(f"trade {f[1] if buying else o[1]} {o[1] if buying else f[1]} {o[0]} {k} {fee}")
            volume += k
            notional += k * o[0]
            qty -= k
            o[2] -= k
            if not o[2]:
                other.pop(0)
        if qty:
            mine = rest[f[0]]
            mine.append([price, f[1], qty])
            mine.sort(key=lambda o: -o[0] if buying else o[0])
    for side in ("buy", "sell"):
        out += [f"{side} {i} {p} {q}" for p, i, q in rest[side]]
    return "\n".join(out + [f"volume {volume} notional {notional} fees {fees} average {notional // volume if volume else 0}"])


def sheet(s):
    cells = {c: e for c, e in {f[0]: f[2:] for f in rows(s)}.items() if e}
    refs = {c: {t for t in e[::2] if t in cells} for c, e in cells.items()}
    value, left = {}, set(cells)

    def run(e):
        total = None
        for k in range(0, len(e), 2):
            t = e[k]
            if t.isdigit():
                v = int(t)
            elif t not in cells:
                return "#REF"
            else:
                v = value[t]
                if isinstance(v, str):
                    return v
            op = e[k - 1] if k else "="
            if op in ("/", "%") and v == 0:
                return "#DIV"
            if op in ("/", "%"):
                q = abs(total) // abs(v)
                q = q if (total < 0) == (v < 0) else -q
                total = q if op == "/" else total - q * v
            elif op in ("min", "max"):
                total = {"min": min, "max": max}[op](total, v)
            else:
                total = {"=": lambda: v, "+": lambda: total + v, "-": lambda: total - v, "*": lambda: total * v}[op]()
            if abs(total) > 10**12:
                return "#BIG"
        return total

    while ready := [c for c in left if not refs[c] & left]:
        for c in ready:
            value[c] = run(cells[c])
        left -= set(ready)
    value.update(dict.fromkeys(left, "#CYCLE"))
    bad = sum(isinstance(v, str) for v in value.values())
    return "\n".join([f"{c} {value[c]} {sum(c in e[::2] for d, e in cells.items() if d != c)}" for c in sorted(cells)]
                     + [f"ok {len(cells) - bad} errors {bad} share {100 * (len(cells) - bad) // max(1, len(cells))}"])


def seats(s):
    cap, hold = map(int, s.splitlines()[0].split())
    free, state, size, queue, holds, serial, out, area, clock = cap, {}, {}, deque(), {}, 0, [], 0, 0

    def move(t):
        nonlocal area, clock
        area += (cap - free) * (t - clock)
        clock = t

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
            del holds[w]
            move(end)
            state[w] = "idle"
            free += size[w]
            out.append(f"{end} {w} expired")
            serve(end)
        move(t)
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
        elif op == "pay" and now == "holding":
            del holds[u]
            state[u] = "paid"
            out.append(f"{t} {u} paid {size[u]}")
        elif op == "extend" and now == "holding":
            serial += 1
            holds[u] = (t + hold, serial)
            out.append(f"{t} {u} extended")
        elif op == "release" and now in ("holding", "paid") and int(f[3]) < size[u]:
            size[u] -= int(f[3])
            free += int(f[3])
            out.append(f"{t} {u} released {f[3]}")
            serve(t)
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
    return "\n".join(out + [f"free {free} held {held} paid {paid} waiting {len(queue)} use {100 * area // max(1, cap * clock)}"])


def plan(s):
    workers, rest = map(int, s.splitlines()[0].split())
    jobs = {}
    for f in rows(s, 1):
        deps = [d.partition("+") for d in f[2:]]
        jobs[f[0]] = (int(f[1]), {d: int(lag or 0) for d, _, lag in deps})
    order, left = [], set(jobs)
    while ready := sorted(j for j in left if set(jobs[j][1]) <= set(order)):
        order += ready
        left -= set(ready)
    weight = {}
    for j in reversed(order):
        weight[j] = jobs[j][0] + max((weight[k] for k in order if j in jobs[k][1]), default=0)
    end, free, t, wait, out = {}, [0] * workers, 0, 0, []
    todo = sorted(order, key=lambda j: (-weight[j], j))

    def since(j):
        return max((end.get(d, 10**18) + lag for d, lag in jobs[j][1].items()), default=0)

    while todo:
        for w in range(workers):
            j = next((j for j in todo if since(j) <= t), None)
            if free[w] <= t and j:
                todo.remove(j)
                wait += t - since(j)
                end[j] = t + jobs[j][0]
                free[w] = end[j] + rest
                out.append((t, end[j], w + 1, j))
        t += 1
    m = max(end.values(), default=0)
    lines = [" ".join(map(str, r)) for r in sorted(out, key=lambda r: (r[0], r[2]))]
    lines += [f"blocked {j}" for j in sorted(left)]
    idle = workers * m - sum(jobs[j][0] for j in order)
    return "\n".join(lines + [f"makespan {m} idle {idle} wait {wait // max(1, len(order))}"])


ANSWERS = {f.__name__: f for f in (book, sheet, seats, plan)}
