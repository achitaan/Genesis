"""The order in which cells that use each other can be worked out."""


def dependency_order(starts, uses):
    """Yield (cell, on_circle) for all cells reached from `starts`, used cells first.

    `uses(cell)` lists the cells that a cell uses. This is Tarjan's search for strongly
    connected groups, written without recursion because chains of cells can be long.
    """
    index = {}  # cell -> number in the order of discovery
    lowest = {}  # cell -> lowest index known to be reachable within its group
    grouped = set()
    pending = []  # cells found whose group is not complete
    uses_itself = set()

    for start in starts:
        if start in index:
            continue
        index[start] = lowest[start] = len(index)
        pending.append(start)
        path = [(start, iter(uses(start)))]
        while path:
            cell, remaining = path[-1]
            for used in remaining:
                if used == cell:
                    uses_itself.add(cell)
                elif used not in index:
                    index[used] = lowest[used] = len(index)
                    pending.append(used)
                    path.append((used, iter(uses(used))))
                    break
                elif used not in grouped:
                    lowest[cell] = min(lowest[cell], index[used])
            else:
                path.pop()
                if path:
                    user = path[-1][0]
                    lowest[user] = min(lowest[user], lowest[cell])
                if lowest[cell] == index[cell]:
                    group = pending[_last_index(pending, cell):]
                    del pending[-len(group):]
                    grouped.update(group)
                    for member in group:
                        yield member, len(group) > 1 or member in uses_itself


def _last_index(items, item):
    position = len(items) - 1
    while items[position] != item:
        position -= 1
    return position
