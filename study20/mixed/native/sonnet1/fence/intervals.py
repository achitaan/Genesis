"""Sets of numbers kept as rising, separate, inclusive ranges."""


def normalize(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    result: list[tuple[int, int]] = []
    for low, high in sorted(ranges):
        if len(result) > 0 and low <= result[-1][1] + 1:
            if high > result[-1][1]:
                result[-1] = (result[-1][0], high)
        else:
            result.append((low, high))
    return result


def intersect(first: list[tuple[int, int]],
              second: list[tuple[int, int]]) -> list[tuple[int, int]]:
    result: list[tuple[int, int]] = []
    i = 0
    j = 0
    while i < len(first) and j < len(second):
        low = max(first[i][0], second[j][0])
        high = min(first[i][1], second[j][1])
        if low <= high:
            result.append((low, high))
        if first[i][1] < second[j][1]:
            i += 1
        else:
            j += 1
    return result


def subtract(first: list[tuple[int, int]],
             second: list[tuple[int, int]]) -> list[tuple[int, int]]:
    result: list[tuple[int, int]] = []
    for low, high in first:
        start = low
        for other_low, other_high in second:
            if other_high < start or other_low > high:
                continue
            if other_low > start:
                result.append((start, other_low - 1))
            start = other_high + 1
        if start <= high:
            result.append((start, high))
    return result


def contains(ranges: list[tuple[int, int]], value: int) -> bool:
    for low, high in ranges:
        if low <= value <= high:
            return True
    return False
