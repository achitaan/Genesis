import sys


class PlanError(Exception):
    pass


def select(available, cmd):
    count = len(available)
    mode = cmd[0] if cmd else ""
    if mode == "all":
        return available
    if mode == "first":
        n = int(cmd[1])
        if not 1 <= n <= count:
            raise PlanError("count_out_of_range")
        return available[:n]
    if mode == "range":
        a, b = int(cmd[1]), int(cmd[2])
        if not a < b <= count:
            raise PlanError("range_out_of_bounds")
        return available[a:b]
    if mode == "ids":
        requested = cmd[1:]
        if len(requested) > 1000:
            raise PlanError("too_many_units")
        known = set(available)
        seen = set()
        for unit in requested:
            if unit in seen:
                raise PlanError("duplicate_unit_id")
            if unit not in known:
                raise PlanError("unknown_unit_id")
            seen.add(unit)
        return requested
    raise PlanError("selection_mode_unsupported")


def plan(lines):
    selected = select(lines[0].split(), lines[2].split())
    if len(selected) > 1000:
        raise PlanError("too_many_units")
    size = int(lines[1])
    if not 1 <= size <= 1000:
        raise PlanError("invalid_units_per_job")
    waves = [selected[i:i + size] for i in range(0, len(selected), size)]
    if len(waves) > 64:
        raise PlanError("too_many_waves")
    return "\n".join(" ".join([str(i)] + w) for i, w in enumerate(waves))


def main():
    try:
        print(plan(sys.stdin.read().splitlines()))
    except PlanError as error:
        print(error)


if __name__ == "__main__":
    main()
