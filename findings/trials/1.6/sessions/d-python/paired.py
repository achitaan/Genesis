import sys


def main():
    lines = sys.stdin.read().splitlines()
    higher = lines[0] == "higher"
    ids = lines[1].split()
    records = {}
    for line in lines[2:]:
        f = line.split()
        if not f:
            continue
        side, key, status, value = f
        records.setdefault((side, key), []).append((status, int(value)))
    names = ("paired", "unpaired", "failed", "partial", "noValue",
             "improved", "regressed", "unchanged")
    count = dict.fromkeys(names, 0)
    for key in ids:
        b = records.get(("B", key), [])
        c = records.get(("C", key), [])
        if len(b) != 1 or len(c) != 1:
            count["unpaired"] += 1
            continue
        (bs, bv), (cs, cv) = b[0], c[0]
        for status, name in (("error", "failed"), ("partial", "partial"), ("missing", "noValue")):
            if status in (bs, cs):
                count[name] += 1
                break
        else:
            count["paired"] += 1
            if bv == cv:
                count["unchanged"] += 1
            elif (cv > bv) == higher:
                count["improved"] += 1
            else:
                count["regressed"] += 1
    print(len(ids), *(count[n] for n in names))


if __name__ == "__main__":
    main()
