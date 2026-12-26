import sys


class PlanError(Exception):
    pass


def select(available, cmd):
    count = len(available)
    mode = cmd[0] if cmd else ''
    if mode == 'all':
        return available
    if mode == 'first':
        n = int(cmd[1])
        if not 1 <= n <= count:
            raise PlanError('count_out_of_range')
        return available[:n]
    if mode == 'range':
        a, b = int(cmd[1]), int(cmd[2])
        if not a < b <= count:
            raise PlanError('range_out_of_bounds')
        return available[a:b]
    if mode == 'ids':
        ids = cmd[1:]
        if len(ids) > 1000:
            raise PlanError('too_many_units')
        known = set(available)
        seen = set()
        for i in ids:
            if i in seen:
                raise PlanError('duplicate_unit_id')
            if i not in known:
                raise PlanError('unknown_unit_id')
            seen.add(i)
        return ids
    raise PlanError('selection_mode_unsupported')


def main():
    lines = sys.stdin.read().split('\n')
    available = lines[0].split()
    size = int(lines[1])
    try:
        chosen = select(available, lines[2].split())
        if len(chosen) > 1000:
            raise PlanError('too_many_units')
        if not 1 <= size <= 1000:
            raise PlanError('invalid_units_per_job')
        waves = [chosen[i:i + size] for i in range(0, len(chosen), size)]
        if len(waves) > 64:
            raise PlanError('too_many_waves')
    except PlanError as error:
        print(error)
        return
    for index, wave in enumerate(waves):
        print(index, *wave)


if __name__ == '__main__':
    main()
