"""Sets of numbers as sorted tuples of disjoint (first, last) ranges."""


def make(ranges):
    """The union of any ranges, with neighbouring ones joined."""
    result = []
    for first, last in sorted(ranges):
        if result and first <= result[-1][1] + 1:
            if last > result[-1][1]:
                result[-1] = (result[-1][0], last)
        else:
            result.append((first, last))
    return tuple(result)


def subtract(a, b):
    result = []
    index = 0
    for first, last in a:
        while index < len(b) and b[index][1] < first:
            index += 1
        current = index
        while current < len(b) and b[current][0] <= last:
            low, high = b[current]
            if low > first:
                result.append((first, low - 1))
            first = max(first, high + 1)
            current += 1
        if first <= last:
            result.append((first, last))
    return tuple(result)


def intersect(a, b):
    result = []
    i = j = 0
    while i < len(a) and j < len(b):
        low = max(a[i][0], b[j][0])
        high = min(a[i][1], b[j][1])
        if low <= high:
            result.append((low, high))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return tuple(result)


def contains(a, value):
    return any(first <= value <= last for first, last in a)
