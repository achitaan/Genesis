"""Reference answers for the third set of unseen tasks."""


def rows(s, skip=1):
    return [f for f in map(str.split, s.splitlines()[skip:]) if f]


def stock(s):
    items = {}
    for op, i, q, c in rows(s, 0):
        q, c = int(q), int(c)
        it = items.setdefault(i, dict(lots=[], profit=0, bad=0))
        if op == "buy":
            it["lots"].append([q, c])
        elif q > sum(a for a, _ in it["lots"]):
            it["bad"] += 1
        else:
            it["profit"] += q * c
            while q:
                lot = it["lots"][0]
                n = min(q, lot[0])
                it["profit"] -= n * lot[1]
                lot[0] -= n
                q -= n
                if not lot[0]:
                    it["lots"].pop(0)
    out, V, P = [], 0, 0
    for i, it in sorted(items.items()):
        v = sum(a * b for a, b in it["lots"])
        V += v
        P += it["profit"]
        out.append(f"{i} {sum(a for a, _ in it['lots'])} {v} {it['profit']} {it['bad']}")
    return "\n".join(out + [f"total {V} {P}"])


def standings(s):
    win, draw = map(int, s.splitlines()[0].split())
    teams, void = {}, 0
    for h, x, a, y in rows(s):
        if h == a:
            void += 1
            continue
        for t, f, g in ((h, int(x), int(y)), (a, int(y), int(x))):
            r = teams.setdefault(t, dict(w=0, d=0, l=0, f=0, g=0, run=0, best=0))
            r["f"] += f
            r["g"] += g
            r["w" if f > g else "d" if f == g else "l"] += 1
            r["run"] = r["run"] + 1 if f > g else 0
            r["best"] = max(r["best"], r["run"])
    table = []
    for t, r in teams.items():
        table.append((-(r["w"] * win + r["d"] * draw), r["g"] - r["f"], -r["f"], t))
    out = []
    for n, (p, d, f, t) in enumerate(sorted(table), 1):
        r = teams[t]
        out.append(f"{n} {t} {r['w'] + r['d'] + r['l']} {r['w']} {r['d']} {r['l']} {r['f']} {r['g']} {-d} {-p}")
    k, t = min(((-r["best"], t) for t, r in teams.items() if r["best"]), default=(0, "-"))
    return "\n".join(out + [f"void {void}", f"longest {t} {-k}"])


def access(s):
    default, rules, n, out = s.splitlines()[0].strip(), {}, dict(allow=0, deny=0), []
    for f in rows(s):
        if f[0] == "rule":
            rules[f[1], f[2]] = f[3]
            continue
        parts = [p for p in f[2].split("/") if p]
        answer = (default, "default")
        for k in range(len(parts), -1, -1):
            path = "/" + "/".join(parts[:k])
            who = next((w for w in (f[1], "*") if (w, path) in rules), None)
            if who:
                answer = (rules[who, path], f"{who}:{path}")
                break
        n[answer[0]] += 1
        out.append(" ".join(answer))
    return "\n".join(out + [f"allowed {n['allow']} denied {n['deny']}"])


def limiter(s):
    cap, rate = map(int, s.splitlines()[0].split())
    c, out = {}, []
    for n, (t, who, cost) in enumerate(rows(s), 1):
        t, cost = int(t), int(cost)
        b = c.setdefault(who, dict(at=t, tokens=cap, ok=0, bad=0, spent=0))
        b["tokens"] = min(cap, b["tokens"] + (t - b["at"]) * rate)
        b["at"] = t
        if cost <= b["tokens"]:
            b["tokens"] -= cost
            b["ok"] += 1
            b["spent"] += cost
        else:
            b["bad"] += 1
            wait = "never" if cost > cap or not rate else -(-(cost - b["tokens"]) // rate)
            out.append(f"{n} {who} need {wait}")
    return "\n".join(out + [f"{w} {b['ok']} {b['bad']} {b['tokens']} {b['spent']}" for w, b in sorted(c.items())])


ANSWERS = {f.__name__: f for f in (stock, standings, access, limiter)}
