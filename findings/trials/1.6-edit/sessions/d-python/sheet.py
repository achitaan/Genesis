import sys


def rows(s, skip=0):
    return [f for f in map(str.split, s.splitlines()[skip:]) if f]


def sheet(s):
    cells = {}
    for f in rows(s):
        if len(f) > 2:
            cells[f[0]] = f[2:]
        else:
            cells.pop(f[0], None)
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
            if op == "/":
                q = abs(total) // abs(v)
                total = q if (total < 0) == (v < 0) else -q
            elif op == "%":
                r = abs(total) % abs(v)
                total = -r if total < 0 else r
            else:
                total = {"=": lambda: v, "+": lambda: total + v, "-": lambda: total - v, "*": lambda: total * v, "min": lambda: min(total, v), "max": lambda: max(total, v)}[op]()
            if abs(total) > 10**12:
                return "#BIG"
        return total

    while ready := [c for c in left if not refs[c] & left]:
        for c in ready:
            value[c] = run(cells[c])
        left -= set(ready)
    value.update(dict.fromkeys(left, "#CYCLE"))
    bad = sum(isinstance(v, str) for v in value.values())
    uses = dict.fromkeys(cells, 0)
    for c, names in refs.items():
        for t in names - {c}:
            uses[t] += 1
    good = len(cells) - bad
    share = 100 * good // len(cells) if cells else 0
    return "\n".join([f"{c} {value[c]} {uses[c]}" for c in sorted(cells)] + [f"ok {good} errors {bad} share {share}"])


print(sheet(sys.stdin.read()))
