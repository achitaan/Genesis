"""Reference answers for the second set of unseen tasks."""


def rows(s):
    return [f for f in map(str.split, s.splitlines()[1:]) if f]


def sessions(s):
    limit, users = int(s.splitlines()[0]), {}
    for u, t, p in rows(s):
        users.setdefault(u, []).append((int(t), p))
    out = []
    for u, xs in sorted(users.items()):
        xs.sort(key=lambda e: e[0])
        runs = []
        for t, p in xs:
            if runs and t - runs[-1][1] <= limit:
                runs[-1][1] = t
            else:
                runs.append([t, t, p])
        size = [b - a for a, b, _ in runs]
        out.append(f"{u} {len(runs)} {len(xs)} {sum(size)} {max(size)} {runs[size.index(max(size))][2]}")
    return "\n".join(out)


def latency(s):
    slow, routes, bad = int(s.splitlines()[0]), {}, 0
    for r, code, ms in rows(s):
        if not 100 <= int(code) <= 599 or int(ms) > 600000:
            bad += 1
        else:
            routes.setdefault(r, []).append((int(ms), int(code) >= 500))
    out = []
    for r, xs in routes.items():
        v, n = sorted(x for x, _ in xs), len(xs)
        p = [v[-(-q * n // 100) - 1] for q in (50, 95)]
        out.append((-p[1], -n, r, f"{r} {n} {sum(e for _, e in xs)} {sum(x >= slow for x in v)} {p[0]} {p[1]} {v[-1]} {sum(v) // n}"))
    return "\n".join([o[3] for o in sorted(out)] + [f"invalid {bad}"])


def dispatch(s):
    names = s.splitlines()[0].split()
    load, jobs, kind, out = [0] * len(names), [0] * len(names), [None] * len(names), []
    for j, c, k in rows(s):
        w = load.index(min(load))
        start = load[w] + (50 if kind[w] not in (None, k) else 0)
        load[w], kind[w] = start + int(c), k
        jobs[w] += 1
        out.append(f"{j} {names[w]} {start}")
    return "\n".join(out + [f"{n} {a} {b}" for n, a, b in zip(names, jobs, load)] + [f"makespan {max(load)}"])


def invoice(s):
    free, ship = map(int, s.splitlines()[0].split())
    who, coupon = {}, {}
    for f in rows(s):
        if f[0] == "coupon":
            coupon[f[1]] = max(coupon.get(f[1], 0), int(f[2]))
        else:
            q, c, t = map(int, f[2:])
            w = who.setdefault(f[1], [0, 0, 0])
            w[0] += q
            w[1] += q * c
            w[2] += (q * c * t + 5000) // 10000
    out, revenue = [], 0
    for c, (n, sub, tax) in who.items():
        off = sub * coupon.get(c, 0) // 100
        fee = 0 if sub - off >= free else ship
        total = sub - off + tax + fee
        revenue += total
        out.append((-total, c, f"{c} {n} {sub} {off} {tax} {fee} {total}"))
    return "\n".join([o[2] for o in sorted(out)] + [f"revenue {revenue}"])


ANSWERS = {f.__name__: f for f in (sessions, latency, dispatch, invoice)}
