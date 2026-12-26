import sys


def main():
    layer = 'base'
    data = {}
    bad = 0
    for line in sys.stdin.read().split('\n'):
        line = line.strip()
        if not line:
            continue
        w = line.split()
        if w[0] == '#':
            continue
        if len(w) == 2 and w[0] == 'layer':
            layer = w[1]
        elif len(w) == 2 and w[0] == 'unset':
            if w[1] in data:
                del data[w[1]]
            else:
                bad += 1
        elif line.count('=') == 1:
            key, value = (x.strip() for x in line.split('='))
            if len(key.split()) != 1:
                bad += 1
                continue
            count = data[key][1] + 1 if key in data else 0
            data[key] = (layer, count, value)
        else:
            bad += 1
    for key in sorted(data):
        lay, count, value = data[key]
        out = f'{key} {lay} {count}'
        if value:
            out += ' ' + value
        print(out)
    print('bad', bad)


main()
