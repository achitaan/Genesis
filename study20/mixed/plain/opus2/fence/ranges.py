"""Sets of whole numbers as sorted lists of ranges (first, last) that do not touch."""


def normalize(ranges):
    """Sort ranges and join those that overlap or touch."""
    result = []
    for first, last in sorted(ranges):
        if result and first <= result[-1][1] + 1:
            result[-1] = (result[-1][0], max(result[-1][1], last))
        else:
            result.append((first, last))
    return result


def subtract(ranges, others):
    """The numbers of one normalized list that are not in another one."""
    result = []
    index = 0
    for first, last in ranges:
        while index < len(others) and others[index][1] < first:
            index += 1
        position = index
        while position < len(others) and others[position][0] <= last:
            if others[position][0] > first:
                result.append((first, others[position][0] - 1))
            first = others[position][1] + 1
            position += 1
        if first <= last:
            result.append((first, last))
    return result
