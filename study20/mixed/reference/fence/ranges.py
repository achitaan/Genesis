"""Sets of whole numbers, kept as sorted tuples of (first, last) ranges.

Neighbouring ranges are always merged, so equal sets are equal tuples.
"""


def union(ranges):
    """The set of everything in the given (first, last) pairs, in any order."""
    merged = []
    for first, last in sorted(ranges):
        if merged and first <= merged[-1][1] + 1:
            if last > merged[-1][1]:
                merged[-1] = (merged[-1][0], last)
        else:
            merged.append((first, last))
    return tuple(merged)


def intersect(a, b):
    out = []
    i = j = 0
    while i < len(a) and j < len(b):
        first = max(a[i][0], b[j][0])
        last = min(a[i][1], b[j][1])
        if first <= last:
            out.append((first, last))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return tuple(out)


def subtract(a, b):
    out = []
    j = 0
    for first, last in a:
        while j < len(b) and b[j][1] < first:
            j += 1
        k = j
        while k < len(b) and b[k][0] <= last:
            if b[k][0] > first:
                out.append((first, b[k][0] - 1))
            first = b[k][1] + 1
            k += 1
        if first <= last:
            out.append((first, last))
    return tuple(out)


def contains(ranges, value):
    return any(first <= value <= last for first, last in ranges)
