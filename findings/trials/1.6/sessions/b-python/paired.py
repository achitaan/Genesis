import sys


def main():
    lines = sys.stdin.read().splitlines()
    higher = lines[0].strip() == "higher"
    ids = lines[1].split()
    recs = {"B": {}, "C": {}}
    for line in lines[2:]:
        f = line.split()
        if f:
            recs[f[0]].setdefault(f[1], []).append(f[2:])
    paired = unpaired = failed = partial = missing = up = down = same = 0
    for i in ids:
        b = recs["B"].get(i, ())
        c = recs["C"].get(i, ())
        if len(b) != 1 or len(c) != 1:
            unpaired += 1
            continue
        st = (b[0][0], c[0][0])
        if "error" in st:
            failed += 1
        elif "partial" in st:
            partial += 1
        elif "missing" in st:
            missing += 1
        else:
            paired += 1
            d = int(c[0][1]) - int(b[0][1])
            if not higher:
                d = -d
            if d > 0:
                up += 1
            elif d < 0:
                down += 1
            else:
                same += 1
    print(len(ids), paired, unpaired, failed, partial, missing, up, down, same)


main()
