import sys

LIM = 10**12

def main():
    cells = {}
    for line in sys.stdin.read().split('\n'):
        f = line.split()
        if len(f) >= 3 and f[1] == '=':
            cells[f[0]] = f[2:]
    need = {}
    users = {n: [] for n in cells}
    for n, e in cells.items():
        deps = {t for t in e[::2] if not t.isdigit() and t in cells}
        need[n] = len(deps)
        for d in deps:
            users[d].append(n)
    val = {}
    ready = [n for n in cells if not need[n]]

    def look(t):
        if t.isdigit():
            return int(t)
        return val.get(t, '#REF')

    def ev(e):
        a = look(e[0])
        if isinstance(a, str):
            return a
        for k in range(1, len(e) - 1, 2):
            op = e[k]
            b = look(e[k + 1])
            if isinstance(b, str):
                return b
            if op == '+':
                a += b
            elif op == '-':
                a -= b
            elif op == '*':
                a *= b
            else:
                if b == 0:
                    return '#DIV'
                q = abs(a) // abs(b)
                a = -q if (a < 0) != (b < 0) else q
            if a > LIM or a < -LIM:
                return '#BIG'
        return a

    while ready:
        n = ready.pop()
        val[n] = ev(cells[n])
        for u in users[n]:
            need[u] -= 1
            if not need[u]:
                ready.append(u)
    ok = err = 0
    for n in sorted(cells):
        v = val.get(n, '#CYCLE')
        if isinstance(v, str):
            err += 1
        else:
            ok += 1
        print(n, v)
    print(f'ok {ok} errors {err}')

main()
