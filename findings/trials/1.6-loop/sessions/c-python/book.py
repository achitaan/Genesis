import sys

def num(s, hi):
    if not (s.isascii() and s.isdigit()):
        return None
    s = s.lstrip('0')
    if not s or len(s) > 12:
        return None
    v = int(s)
    return v if v <= hi else None

def main():
    used = set()
    book = {'buy': {}, 'sell': {}}  # id -> [price, seq, qty]
    out = []
    vol = notional = seq = 0
    for ln, line in enumerate(sys.stdin.read().split('\n'), 1):
        f = line.split()
        if not f:
            continue
        cmd = f[0]
        if cmd == 'cancel':
            i = f[1] if len(f) > 1 else ''
            for side in book.values():
                if i in side:
                    out.append(f'cancelled {i} {side.pop(i)[2]}')
                    break
            else:
                out.append(f'unknown {i}')
            continue
        p = q = None
        if len(f) == 4:
            p, q = num(f[2], 1000000), num(f[3], 10000)
        if cmd not in book or p is None or q is None:
            out.append(f'bad {ln}')
            continue
        i = f[1]
        if i in used:
            out.append(f'duplicate {i}')
            continue
        used.add(i)
        buy = cmd == 'buy'
        other = book['sell' if buy else 'buy']
        while q and other:
            if buy:
                j = min(other, key=lambda k: (other[k][0], other[k][1]))
            else:
                j = min(other, key=lambda k: (-other[k][0], other[k][1]))
            r = other[j]
            if (r[0] > p) if buy else (r[0] < p):
                break
            n = min(q, r[2])
            b, s = (i, j) if buy else (j, i)
            out.append(f'trade {b} {s} {r[0]} {n}')
            vol += n
            notional += n * r[0]
            q -= n
            r[2] -= n
            if not r[2]:
                del other[j]
        if q:
            seq += 1
            book[cmd][i] = [p, seq, q]
    for side, sign in (('buy', -1), ('sell', 1)):
        for i, r in sorted(book[side].items(), key=lambda kv: (sign * kv[1][0], kv[1][1])):
            out.append(f'{side} {i} {r[0]} {r[2]}')
    out.append(f'volume {vol} notional {notional}')
    print('\n'.join(out))

main()
