import sys


def select(units, command):
    mode = command[0] if command else ""
    if mode == "all":
        return units, None
    if mode == "first":
        n = int(command[1])
        if not 1 <= n <= len(units):
            return None, "count_out_of_range"
        return units[:n], None
    if mode == "range":
        a, b = int(command[1]), int(command[2])
        if not a < b <= len(units):
            return None, "range_out_of_bounds"
        return units[a:b], None
    if mode == "ids":
        requested = command[1:]
        if len(requested) > 1000:
            return None, "too_many_units"
        available = set(units)
        seen = set()
        for unit in requested:
            if unit in seen:
                return None, "duplicate_unit_id"
            if unit not in available:
                return None, "unknown_unit_id"
            seen.add(unit)
        return requested, None
    return None, "selection_mode_unsupported"


def main():
    lines = sys.stdin.read().split("\n")
    units = lines[0].split()
    size = int(lines[1])
    selected, error = select(units, lines[2].split())
    if error is None:
        if len(selected) > 1000:
            error = "too_many_units"
        elif not 1 <= size <= 1000:
            error = "invalid_units_per_job"
        elif (len(selected) + size - 1) // size > 64:
            error = "too_many_waves"
    if error:
        print(error)
        return
    for index, start in enumerate(range(0, len(selected), size)):
        print(index, *selected[start:start + size])


if __name__ == "__main__":
    main()
