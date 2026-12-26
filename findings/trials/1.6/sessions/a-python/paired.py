import sys


def main():
    lines = sys.stdin.read().splitlines()
    higher = lines[0].strip() == "higher"
    selected = lines[1].split()
    sides = {"B": {}, "C": {}}
    for line in lines[2:]:
        f = line.split()
        if f:
            sides[f[0]].setdefault(f[1], []).append(f)
    paired = unpaired = failed = partial = novalue = 0
    improved = regressed = unchanged = 0
    for x in selected:
        b = sides["B"].get(x, ())
        c = sides["C"].get(x, ())
        if len(b) != 1 or len(c) != 1:
            unpaired += 1
            continue
        b, c = b[0], c[0]
        st = (b[2], c[2])
        if "error" in st:
            failed += 1
        elif "partial" in st:
            partial += 1
        elif "missing" in st:
            novalue += 1
        else:
            paired += 1
            d = int(c[3]) - int(b[3])
            if not higher:
                d = -d
            if d > 0:
                improved += 1
            elif d < 0:
                regressed += 1
            else:
                unchanged += 1
    print(len(selected), paired, unpaired, failed, partial, novalue,
          improved, regressed, unchanged)


main()
