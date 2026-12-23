"""Reference answers for the four unseen tasks."""


def ledger(s):
    lines = s.splitlines()
    fee, bal, limit = int(lines[0]), {}, {}
    n = dict.fromkeys("accepted exists unknown same amount limit fees".split(), 0)
    for f in map(str.split, lines[1:]):
        if not f:
            continue
        op, ids, x = f[0], f[1:-1], int(f[-1])
        if op == "open":
            why = "exists" if ids[0] in bal else ""
        elif any(i not in bal for i in ids):
            why = "unknown"
        elif op == "move" and ids[0] == ids[1]:
            why = "same"
        elif not 1 <= x <= 1000000:
            why = "amount"
        elif op == "move" and bal[ids[0]] - x - fee < -limit[ids[0]]:
            why = "limit"
        else:
            why = ""
        n[why or "accepted"] += 1
        if why:
            continue
        if op == "open":
            bal[ids[0]], limit[ids[0]] = 0, x
        elif op == "deposit":
            bal[ids[0]] += x
        else:
            bal[ids[0]] -= x + fee
            bal[ids[1]] += x
            n["fees"] += fee
    return "\n".join([" ".join(map(str, n.values()))] + [f"{i} {bal[i]} {limit[i]}" for i in sorted(bal)])


def rooms(s):
    lines = s.splitlines()
    gap, all_ = int(lines[0]), {}
    for f in map(str.split, lines[1:]):
        if f:
            all_.setdefault(f[0], []).append((int(f[1]), int(f[2])))
    out = []
    for room, xs in sorted(all_.items()):
        blocks = []
        for a, b in sorted(xs):
            if blocks and a <= blocks[-1][1] + gap:
                blocks[-1][1] = max(blocks[-1][1], b)
            else:
                blocks.append([a, b])
        size = [b - a for a, b in blocks]
        out.append(f"{room} {len(size)} {sum(size)} {max(size)} {len(xs)}")
    return "\n".join(out)


def config(s):
    layer, keys, bad = "base", {}, 0
    for line in s.splitlines():
        line = line.strip()
        w = line.split()
        if not w or w[0] == "#":
            continue
        if w[0] == "layer" and len(w) == 2:
            layer = w[1]
        elif w[0] == "unset" and len(w) == 2:
            bad += keys.pop(w[1], None) is None
        elif line.count("=") == 1 and len(line.split("=")[0].split()) == 1:
            k, v = (x.strip() for x in line.split("="))
            keys[k] = (layer, keys[k][1] + 1 if k in keys else 0, v)
        else:
            bad += 1
    return "\n".join([" ".join([k, a, str(n)] + ([v] if v else [])) for k, (a, n, v) in sorted(keys.items())] + [f"bad {bad}"])


def rank(s):
    lines = s.splitlines()
    top, best, count = int(lines[0]), {}, {}
    for f in map(str.split, lines[1:]):
        if f:
            key = (-int(f[1]), int(f[2]))
            best[f[0]] = min(best.get(f[0], key), key)
            count[f[0]] = count.get(f[0], 0) + 1
    out, place, last = [], 0, None
    for i, (key, p) in enumerate(sorted((k, p) for p, k in best.items()), 1):
        if key != last:
            place, last = i, key
        if place <= top:
            out.append(f"{place} {p} {-key[0]} {key[1]} {count[p]}")
    return "\n".join(out)


ANSWERS = {f.__name__: f for f in (ledger, rooms, config, rank)}
