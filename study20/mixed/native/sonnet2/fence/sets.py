"""Sets of numbers as sorted lists of ranges that neither touch nor overlap."""


def make(ranges):
    """The set that holds all the given ranges (first, last)."""
    result = []
    for pair in sorted(ranges):
        if len(result) > 0 and pair[0] <= result[-1][1] + 1:
            if pair[1] > result[-1][1]:
                result[-1] = (result[-1][0], pair[1])
        else:
            result.append(pair)
    return result


def union(a, b):
    return make(a + b)


def subtract(a, b):
    result = []
    for pair in a:
        first = pair[0]
        last = pair[1]
        for other in b:
            if other[1] < first or other[0] > last:
                continue
            if other[0] > first:
                result.append((first, other[0] - 1))
            first = other[1] + 1
        if first <= last:
            result.append((first, last))
    return result


def intersect(a, b):
    result = []
    for x in a:
        for y in b:
            first = max(x[0], y[0])
            last = min(x[1], y[1])
            if first <= last:
                result.append((first, last))
    return result


def contains(a, value):
    for pair in a:
        if pair[0] <= value <= pair[1]:
            return True
    return False
