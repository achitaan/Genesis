import sys


class PlanError(Exception):
    pass


def select(units, cmd):
    mode = cmd[0] if cmd else ""
    if mode == "all":
        return units
    if mode == "first":
        n = int(cmd[1])
        if not 1 <= n <= len(units):
            raise PlanError("count_out_of_range")
        return units[:n]
    if mode == "range":
        a, b = int(cmd[1]), int(cmd[2])
        if not a < b <= len(units):
            raise PlanError("range_out_of_bounds")
        return units[a:b]
    if mode == "ids":
        req = cmd[1:]
        if len(req) > 1000:
            raise PlanError("too_many_units")
        available = set(units)
        seen = set()
        for x in req:
            if x in seen:
                raise PlanError("duplicate_unit_id")
            if x not in available:
                raise PlanError("unknown_unit_id")
            seen.add(x)
        return req
    raise PlanError("selection_mode_unsupported")


def main():
    lines = sys.stdin.read().splitlines()
    units = lines[0].split()
    size = int(lines[1])
    try:
        chosen = select(units, lines[2].split())
        if len(chosen) > 1000:
            raise PlanError("too_many_units")
        if not 1 <= size <= 1000:
            raise PlanError("invalid_units_per_job")
        if (len(chosen) + size - 1) // size > 64:
            raise PlanError("too_many_waves")
    except PlanError as error:
        print(error)
        return
    for i in range(0, len(chosen), size):
        print(i // size, " ".join(chosen[i:i + size]))


if __name__ == "__main__":
    main()
