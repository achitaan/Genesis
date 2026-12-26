import sys


def plan(lines):
    avail = lines[0].split()
    size = int(lines[1])
    cmd = lines[2].split()
    mode = cmd[0] if cmd else ""
    if mode == "all":
        sel = avail
    elif mode == "first":
        n = int(cmd[1])
        if not 1 <= n <= len(avail):
            return "count_out_of_range"
        sel = avail[:n]
    elif mode == "range":
        a, b = int(cmd[1]), int(cmd[2])
        if not a < b <= len(avail):
            return "range_out_of_bounds"
        sel = avail[a:b]
    elif mode == "ids":
        sel = cmd[1:]
        if len(sel) > 1000:
            return "too_many_units"
        known = set(avail)
        seen = set()
        for x in sel:
            if x in seen:
                return "duplicate_unit_id"
            if x not in known:
                return "unknown_unit_id"
            seen.add(x)
    else:
        return "selection_mode_unsupported"
    if len(sel) > 1000:
        return "too_many_units"
    if not 1 <= size <= 1000:
        return "invalid_units_per_job"
    waves = [sel[i:i + size] for i in range(0, len(sel), size)]
    if len(waves) > 64:
        return "too_many_waves"
    return "\n".join(f"{i} {' '.join(w)}" for i, w in enumerate(waves))


print(plan(sys.stdin.read().splitlines()))
