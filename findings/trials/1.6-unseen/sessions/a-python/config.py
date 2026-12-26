import sys


def main():
    layer = "base"
    keys = {}
    bad = 0
    for line in sys.stdin.read().split("\n"):
        line = line.strip()
        w = line.split()
        if not w or w[0] == "#":
            continue
        if len(w) == 2 and w[0] == "layer":
            layer = w[1]
        elif len(w) == 2 and w[0] == "unset":
            if keys.pop(w[1], None) is None:
                bad += 1
        elif line.count("=") == 1:
            k, v = line.split("=")
            kw = k.split()
            if len(kw) != 1:
                bad += 1
                continue
            k = kw[0]
            count = keys[k][1] + 1 if k in keys else 0
            keys[k] = (layer, count, v.strip())
        else:
            bad += 1
    for k in sorted(keys):
        name, count, v = keys[k]
        print(f"{k} {name} {count}" + (" " + v if v else ""))
    print("bad", bad)


main()
