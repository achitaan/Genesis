import sys


def main():
    lines = sys.stdin.read().splitlines()
    higher = lines[0].strip() == "higher"
    selected = lines[1].split()
    sides = {"B": {}, "C": {}}
    for line in lines[2:]:
        fields = line.split()
        if fields:
            side, unit, status, value = fields
            sides[side].setdefault(unit, []).append((status, value))
    unpaired = failed = partial = no_value = 0
    improved = regressed = unchanged = 0
    for unit in selected:
        b = sides["B"].get(unit, ())
        c = sides["C"].get(unit, ())
        if len(b) != 1 or len(c) != 1:
            unpaired += 1
            continue
        statuses = (b[0][0], c[0][0])
        if "error" in statuses:
            failed += 1
        elif "partial" in statuses:
            partial += 1
        elif "missing" in statuses:
            no_value += 1
        else:
            delta = int(c[0][1]) - int(b[0][1])
            if not higher:
                delta = -delta
            if delta > 0:
                improved += 1
            elif delta < 0:
                regressed += 1
            else:
                unchanged += 1
    print(len(selected), improved + regressed + unchanged, unpaired, failed,
          partial, no_value, improved, regressed, unchanged)


main()
