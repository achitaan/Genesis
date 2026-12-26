import sys


def plan(lines):
    units = lines[0].split()
    size = int(lines[1])
    cmd = lines[2].split()
    mode, args = cmd[0], cmd[1:]
    if mode == "all":
        sel = units
    elif mode == "first":
        n = int(args[0])
        if not 1 <= n <= len(units):
            return "count_out_of_range"
        sel = units[:n]
    elif mode == "range":
        a, b = int(args[0]), int(args[1])
        if not a < b <= len(units):
            return "range_out_of_bounds"
        sel = units[a:b]
    elif mode == "ids":
        if len(args) > 1000:
            return "too_many_units"
        known, seen = set(units), set()
        for x in args:
            if x in seen:
                return "duplicate_unit_id"
            if x not in known:
                return "unknown_unit_id"
            seen.add(x)
        sel = args
    else:
        return "selection_mode_unsupported"
    if len(sel) > 1000:
        return "too_many_units"
    if not 1 <= size <= 1000:
        return "invalid_units_per_job"
    if (len(sel) + size - 1) // size > 64:
        return "too_many_waves"
    return "\n".join(
        " ".join([str(w)] + sel[i:i + size])
        for w, i in enumerate(range(0, len(sel), size)))


print(plan(sys.stdin.read().splitlines()))
