import sys


def main():
    lines = sys.stdin.read().split('\n')
    direction = lines[0].strip()
    ids = lines[1].split()
    records = {'B': {}, 'C': {}}
    for line in lines[2:]:
        f = line.split()
        if not f:
            continue
        side, ident, status, value = f
        records[side].setdefault(ident, []).append((status, int(value)))
    paired = unpaired = failed = partial = novalue = 0
    improved = regressed = unchanged = 0
    for ident in ids:
        b = records['B'].get(ident, [])
        c = records['C'].get(ident, [])
        if len(b) != 1 or len(c) != 1:
            unpaired += 1
            continue
        statuses = (b[0][0], c[0][0])
        if 'error' in statuses:
            failed += 1
        elif 'partial' in statuses:
            partial += 1
        elif 'missing' in statuses:
            novalue += 1
        else:
            paired += 1
            diff = c[0][1] - b[0][1]
            if direction == 'lower':
                diff = -diff
            if diff > 0:
                improved += 1
            elif diff < 0:
                regressed += 1
            else:
                unchanged += 1
    print(len(ids), paired, unpaired, failed, partial, novalue,
          improved, regressed, unchanged)


if __name__ == '__main__':
    main()
