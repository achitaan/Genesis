import sys

LIM = 10**12
cells = {}
for line in sys.stdin.read().split("\n"):
    f = line.split()
    if f:
        cells[f[0]] = f[2:]
val = {}


def look(t):
    if t.isdigit():
        return int(t)
    return val[t] if t in cells else "#REF"


def evaluate(e):
    acc = look(e[0])
    if isinstance(acc, str):
        return acc
    for i in range(1, len(e) - 1, 2):
        op, b = e[i], look(e[i + 1])
        if isinstance(b, str):
            return b
        if op == "+":
            acc += b
        elif op == "-":
            acc -= b
        elif op == "*":
            acc *= b
        else:
            if b == 0:
                return "#DIV"
            q = abs(acc) // abs(b)
            acc = q if (acc < 0) == (b < 0) else -q
        if abs(acc) > LIM:
            return "#BIG"
    return acc


# Resolve cells once all their defined references are resolved; leftovers
# are on, or depend on, a cycle.
todo = {n: {t for t in e[::2] if t in cells} for n, e in cells.items()}
while True:
    ready = [n for n, d in todo.items() if all(t in val for t in d)]
    if not ready:
        break
    for n in ready:
        val[n] = evaluate(cells[n])
        del todo[n]
for n in todo:
    val[n] = "#CYCLE"
bad = 0
for n in sorted(val):
    print(n, val[n])
    bad += isinstance(val[n], str)
print(f"ok {len(val) - bad} errors {bad}")
