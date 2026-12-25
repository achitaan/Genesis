"""Sets of whole numbers.

A set is a list of ranges (first, last) in rising order that neither overlap
nor touch, so that equal sets are equal lists."""
from bisect import bisect_right


def union(ranges):
    """The set of everything in the given ranges, which may be in any order."""
    result = []
    for first, last in sorted(ranges):
        if result and first <= result[-1][1] + 1:
            result[-1] = (result[-1][0], max(result[-1][1], last))
        else:
            result.append((first, last))
    return result


def difference(numbers, removed):
    """The set `numbers` without the set `removed`."""
    result = []
    index = 0
    for first, last in numbers:
        while index < len(removed) and removed[index][1] < first:
            index += 1
        position = index
        while position < len(removed) and removed[position][0] <= last:
            if first < removed[position][0]:
                result.append((first, removed[position][0] - 1))
            first = removed[position][1] + 1
            position += 1
        if first <= last:
            result.append((first, last))
    return result


def contains(numbers, number):
    index = bisect_right(numbers, number, key=lambda pair: pair[0]) - 1
    return index >= 0 and number <= numbers[index][1]


def memberships(sets):
    """For each number, the sets that contain it can be written as a bit mask,
    with bit i for sets[i]. Return all masks that occur, without 0."""
    changes = {}
    for index, numbers in enumerate(sets):
        for first, last in numbers:
            changes[first] = changes.get(first, 0) ^ (1 << index)
            changes[last + 1] = changes.get(last + 1, 0) ^ (1 << index)
    masks = set()
    mask = 0
    for position in sorted(changes):
        mask ^= changes[position]
        masks.add(mask)
    masks.discard(0)
    return masks
