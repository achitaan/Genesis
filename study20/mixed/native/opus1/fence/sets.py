"""Sets of whole numbers, kept as lists of ranges.

A set is always in its normal form: rising order, and as few ranges as possible.
"""


class Range:
    def __init__(self, first: int, last: int) -> None:
        self.first = first
        self.last = last


def normal_set(ranges: list[Range]) -> list[Range]:
    """The set of everything in the ranges, which may overlap and have any order."""
    result: list[Range] = []
    for item in sorted(ranges, key=lambda r: r.first):
        if len(result) > 0 and item.first <= result[len(result) - 1].last + 1:
            before = result[len(result) - 1]
            if item.last > before.last:
                result[len(result) - 1] = Range(before.first, item.last)
        else:
            result.append(item)
    return result


def intersect(left: list[Range], right: list[Range]) -> list[Range]:
    result: list[Range] = []
    i = 0
    j = 0
    while i < len(left) and j < len(right):
        first = max(left[i].first, right[j].first)
        last = min(left[i].last, right[j].last)
        if first <= last:
            result.append(Range(first, last))
        if left[i].last < right[j].last:
            i += 1
        else:
            j += 1
    return result


def subtract(left: list[Range], right: list[Range]) -> list[Range]:
    result: list[Range] = []
    j = 0
    for item in left:
        first = item.first
        while j < len(right) and right[j].last < first:
            j += 1
        k = j
        while k < len(right) and right[k].first <= item.last:
            if right[k].first > first:
                result.append(Range(first, right[k].first - 1))
            first = right[k].last + 1
            k += 1
        if first <= item.last:
            result.append(Range(first, item.last))
    return result


def contains(ranges: list[Range], number: int) -> bool:
    for item in ranges:
        if item.first <= number <= item.last:
            return True
    return False
