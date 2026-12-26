import sys

LIM = 1000000000000

def evaluate(expr, cells, val):
    acc = None
    op = None
    for n, t in enumerate(expr):
        if n % 2:
            op = t
            continue
        if t[0].isdigit():
            v = int(t)
        elif t not in cells:
            return '#REF'
        else:
            v = val[t]
            if isinstance(v, str):
                return v
        if op is None:
            acc = v
            continue
        if op == '+':
            acc += v
        elif op == '-':
            acc -= v
        elif op == '*':
            acc *= v
        else:
            if v == 0:
                return '#DIV'
            q = abs(acc) // abs(v)
            acc = q if (acc < 0) == (v < 0) else -q
        if acc > LIM or acc < -LIM:
            return '#BIG'
    return acc

def main():
    cells = {}
    for line in sys.stdin.read().split('\n'):
        f = line.split()
        if len(f) >= 3 and f[1] == '=':
            cells[f[0]] = f[2:]
    deps = {k: {t for t in e[::2] if t in cells} for k, e in cells.items()}
    users = {k: [] for k in cells}
    left = {}
    for k, d in deps.items():
        left[k] = len(d)
        for x in d:
            users[x].append(k)
    val = {}
    stack = [k for k in cells if not left[k]]
    while stack:
        k = stack.pop()
        val[k] = evaluate(cells[k], cells, val)
        for u in users[k]:
            left[u] -= 1
            if not left[u]:
                stack.append(u)
    errors = 0
    for k in sorted(cells):
        v = val.get(k, '#CYCLE')
        errors += isinstance(v, str)
        print(k, v)
    print('ok %d errors %d' % (len(cells) - errors, errors))

main()
