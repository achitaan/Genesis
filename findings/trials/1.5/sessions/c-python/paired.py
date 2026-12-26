import sys


def main():
    lines = sys.stdin.read().splitlines()
    higher = lines[0] == "higher"
    ids = lines[1].split()
    records = {"B": {}, "C": {}}
    for line in lines[2:]:
        if not line:
            continue
        fields = line.split()
        side, unit, status = fields[:3]
        value = int(fields[3]) if status == "ok" else None
        records[side].setdefault(unit, []).append((status, value))
    paired = unpaired = failed = partial = no_value = 0
    improved = regressed = unchanged = 0
    for unit in ids:
        base = records["B"].get(unit, ())
        cand = records["C"].get(unit, ())
        if len(base) != 1 or len(cand) != 1:
            unpaired += 1
            continue
        (bs, bv), (cs, cv) = base[0], cand[0]
        statuses = (bs, cs)
        if "error" in statuses:
            failed += 1
        elif "partial" in statuses:
            partial += 1
        elif "missing" in statuses:
            no_value += 1
        else:
            paired += 1
            if bv == cv:
                unchanged += 1
            elif (cv > bv) == higher:
                improved += 1
            else:
                regressed += 1
    print(len(ids), paired, unpaired, failed, partial, no_value,
          improved, regressed, unchanged)


if __name__ == "__main__":
    main()
