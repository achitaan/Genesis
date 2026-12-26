import sys


def select(units, command):
    mode, args = command[0], command[1:]
    if mode == "all":
        return units, None
    if mode == "first":
        n = int(args[0])
        if not 1 <= n <= len(units):
            return None, "count_out_of_range"
        return units[:n], None
    if mode == "range":
        a, b = int(args[0]), int(args[1])
        if not a < b <= len(units):
            return None, "range_out_of_bounds"
        return units[a:b], None
    if mode == "ids":
        if len(args) > 1000:
            return None, "too_many_units"
        available, seen = set(units), set()
        for unit in args:
            if unit in seen:
                return None, "duplicate_unit_id"
            if unit not in available:
                return None, "unknown_unit_id"
            seen.add(unit)
        return args, None
    return None, "selection_mode_unsupported"


def plan(lines):
    size = int(lines[1])
    chosen, error = select(lines[0].split(), lines[2].split() or [""])
    if error:
        return error
    if len(chosen) > 1000:
        return "too_many_units"
    if not 1 <= size <= 1000:
        return "invalid_units_per_job"
    if (len(chosen) + size - 1) // size > 64:
        return "too_many_waves"
    return "\n".join(
        " ".join([str(i // size)] + chosen[i:i + size])
        for i in range(0, len(chosen), size))


print(plan(sys.stdin.read().splitlines() + [""]))
