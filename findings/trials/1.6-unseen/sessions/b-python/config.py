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
            k, v = (x.strip() for x in line.split("="))
            if len(k.split()) != 1:
                bad += 1
            else:
                count = keys[k][1] + 1 if k in keys else 0
                keys[k] = (layer, count, v)
        else:
            bad += 1
    for k in sorted(keys):
        lay, count, v = keys[k]
        print(f"{k} {lay} {count}" + (" " + v if v else ""))
    print("bad", bad)


main()
