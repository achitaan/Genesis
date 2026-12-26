import sys

LIM = 10 ** 12
cells = {}
for line in sys.stdin.read().split("\n"):
    f = line.split()
    if f:
        cells[f[0]] = f[2:]
val = {}


def look(t):
    if t[0].isdigit():
        return int(t)
    return val.get(t, "#REF")


def ev(e):
    a = look(e[0])
    if isinstance(a, str):
        return a
    for k in range(1, len(e), 2):
        op, b = e[k], look(e[k + 1])
        if isinstance(b, str):
            return b
        if op == "+":
            a += b
        elif op == "-":
            a -= b
        elif op == "*":
            a *= b
        else:
            if b == 0:
                return "#DIV"
            q = abs(a) // abs(b)
            a = q if (a < 0) == (b < 0) else -q
        if abs(a) > LIM:
            return "#BIG"
    return a


todo = {c: {t for t in e[::2] if t in cells} for c, e in cells.items()}
while True:
    ready = [c for c, d in todo.items() if all(t in val for t in d)]
    if not ready:
        break
    for c in ready:
        val[c] = ev(cells[c])
        del todo[c]
for c in todo:
    val[c] = "#CYCLE"
for c in sorted(val):
    print(c, val[c])
bad = sum(isinstance(v, str) for v in val.values())
print(f"ok {len(val) - bad} errors {bad}")
