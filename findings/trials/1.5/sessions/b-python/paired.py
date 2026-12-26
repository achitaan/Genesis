import sys


def main():
    lines = sys.stdin.read().splitlines()
    higher = lines[0].strip() == "higher"
    ids = lines[1].split()
    sides = {"B": {}, "C": {}}
    for line in lines[2:]:
        f = line.split()
        if f:
            sides[f[0]].setdefault(f[1], []).append((f[2], int(f[3])))
    paired = unpaired = failed = partial = novalue = 0
    improved = regressed = unchanged = 0
    for i in ids:
        b = sides["B"].get(i, ())
        c = sides["C"].get(i, ())
        if len(b) != 1 or len(c) != 1:
            unpaired += 1
            continue
        (bs, bv), (cs, cv) = b[0], c[0]
        st = (bs, cs)
        if "error" in st:
            failed += 1
        elif "partial" in st:
            partial += 1
        elif "missing" in st:
            novalue += 1
        else:
            paired += 1
            if bv == cv:
                unchanged += 1
            elif (cv > bv) == higher:
                improved += 1
            else:
                regressed += 1
    print(len(ids), paired, unpaired, failed, partial, novalue,
          improved, regressed, unchanged)


main()
