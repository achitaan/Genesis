import sys


def select(units, cmd):
    mode = cmd[0] if cmd else ""
    if mode == "all":
        return None, units
    if mode == "first":
        n = int(cmd[1])
        if not 1 <= n <= len(units):
            return "count_out_of_range", []
        return None, units[:n]
    if mode == "range":
        a, b = int(cmd[1]), int(cmd[2])
        if not a < b <= len(units):
            return "range_out_of_bounds", []
        return None, units[a:b]
    if mode == "ids":
        ids = cmd[1:]
        if len(ids) > 1000:
            return "too_many_units", []
        known, seen = set(units), set()
        for i in ids:
            if i in seen:
                return "duplicate_unit_id", []
            if i not in known:
                return "unknown_unit_id", []
            seen.add(i)
        return None, ids
    return "selection_mode_unsupported", []


def main():
    lines = sys.stdin.read().splitlines()
    size = int(lines[1])
    err, sel = select(lines[0].split(), lines[2].split() if len(lines) > 2 else [])
    if not err:
        if len(sel) > 1000:
            err = "too_many_units"
        elif not 1 <= size <= 1000:
            err = "invalid_units_per_job"
        elif (len(sel) + size - 1) // size > 64:
            err = "too_many_waves"
    if err:
        print(err)
        return
    for w, i in enumerate(range(0, len(sel), size)):
        print(w, *sel[i:i + size])


main()
