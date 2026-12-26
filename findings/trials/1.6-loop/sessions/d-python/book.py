import sys

def num(s, hi):
    if not (s.isascii() and s.isdigit()):
        return None
    s = s.lstrip('0')
    if not s or len(s) > 8:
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
        if f[0] == 'cancel':
            if len(f) != 2:
                out.append('bad %d' % ln)
                continue
            i = f[1]
            for side in book.values():
                if i in side:
                    out.append('cancelled %s %d' % (i, side.pop(i)[2]))
                    break
            else:
                out.append('unknown ' + i)
            continue
        ok = f[0] in book and len(f) == 4
        if ok:
            price = num(f[2], 1000000)
            qty = num(f[3], 10000)
            ok = price is not None and qty is not None
        if not ok:
            out.append('bad %d' % ln)
            continue
        side, i = f[0], f[1]
        if i in used:
            out.append('duplicate ' + i)
            continue
        used.add(i)
        buy = side == 'buy'
        other = book['sell' if buy else 'buy']
        sign = 1 if buy else -1
        cands = sorted((sign * o[0], o[1], k) for k, o in other.items()
                       if sign * o[0] <= sign * price)
        for _, _, k in cands:
            if not qty:
                break
            o = other[k]
            q = min(qty, o[2])
            qty -= q
            o[2] -= q
            vol += q
            notional += q * o[0]
            out.append('trade %s %s %d %d' % (i if buy else k, k if buy else i, o[0], q))
            if not o[2]:
                del other[k]
        if qty:
            seq += 1
            book[side][i] = [price, seq, qty]
    for side, sign in (('buy', -1), ('sell', 1)):
        for k, o in sorted(book[side].items(), key=lambda kv: (sign * kv[1][0], kv[1][1])):
            out.append('%s %s %d %d' % (side, k, o[0], o[2]))
    out.append('volume %d notional %d' % (vol, notional))
    print('\n'.join(out))

main()
