"""Sets of numbers as tuples of (first, last) ranges, sorted and apart."""

EMPTY = ()


def normalize(ranges):
    result = []
    for first, last in sorted(ranges):
        if result and first <= result[-1][1] + 1:
            if last > result[-1][1]:
                result[-1] = (result[-1][0], last)
        else:
            result.append((first, last))
    return tuple(result)


def union(sets):
    return normalize(r for one in sets for r in one)


def intersection(a, b):
    result = []
    i = j = 0
    while i < len(a) and j < len(b):
        first = max(a[i][0], b[j][0])
        last = min(a[i][1], b[j][1])
        if first <= last:
            result.append((first, last))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return tuple(result)


def difference(a, b):
    result = []
    j = 0
    for first, last in a:
        while j < len(b) and b[j][1] < first:
            j += 1
        k = j
        while k < len(b) and b[k][0] <= last:
            if b[k][0] > first:
                result.append((first, b[k][0] - 1))
            first = b[k][1] + 1
            k += 1
        if first <= last:
            result.append((first, last))
    return tuple(result)


def contains(a, value):
    return any(first <= value <= last for first, last in a)
