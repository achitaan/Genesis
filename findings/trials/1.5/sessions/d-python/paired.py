import sys


def main():
    lines = sys.stdin.read().split("\n")
    direction = lines[0].strip()
    ids = lines[1].split()
    records = {"B": {}, "C": {}}
    for line in lines[2:]:
        fields = line.split()
        if not fields:
            continue
        side, unit, status, value = fields
        records[side].setdefault(unit, []).append((status, int(value)))
    names = ["paired", "unpaired", "failed", "partial", "noValue",
             "improved", "regressed", "unchanged"]
    counts = dict.fromkeys(names, 0)
    for unit in ids:
        base = records["B"].get(unit, [])
        cand = records["C"].get(unit, [])
        if len(base) != 1 or len(cand) != 1:
            counts["unpaired"] += 1
            continue
        (bs, bv), (cs, cv) = base[0], cand[0]
        for status, name in (("error", "failed"), ("partial", "partial"),
                             ("missing", "noValue")):
            if status in (bs, cs):
                counts[name] += 1
                break
        else:
            counts["paired"] += 1
            if bv == cv:
                counts["unchanged"] += 1
            elif (cv > bv) == (direction == "higher"):
                counts["improved"] += 1
            else:
                counts["regressed"] += 1
    print(len(ids), *(counts[name] for name in names))


if __name__ == "__main__":
    main()
