"""Sets of whole numbers as sorted lists of ranges that neither touch nor overlap.

Addresses are numbers of 32 bits. Services are numbers too: first the tcp ports, then the udp
ports, then icmp.
"""

PORTS = 65536
UDP = PORTS
ICMP = 2 * PORTS
ALL_ADDRESSES = [(0, 4294967295)]
ALL_SERVICES = [(0, ICMP)]


def union(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Any ranges, joined to a set."""
    result: list[tuple[int, int]] = []
    for low, high in sorted(ranges):
        if len(result) > 0 and low <= result[-1][1] + 1:
            first, last = result[-1]
            result[-1] = (first, max(last, high))
        else:
            result.append((low, high))
    return result


def intersection(first: list[tuple[int, int]], second: list[tuple[int, int]]
                 ) -> list[tuple[int, int]]:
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


def difference(first: list[tuple[int, int]], second: list[tuple[int, int]]
               ) -> list[tuple[int, int]]:
    result: list[tuple[int, int]] = []
    j = 0
    for low, high in first:
        start = low
        while j < len(second) and second[j][1] < start:
            j += 1
        k = j
        while k < len(second) and second[k][0] <= high:
            if second[k][0] > start:
                result.append((start, second[k][0] - 1))
            start = second[k][1] + 1
            k += 1
        if start <= high:
            result.append((start, high))
    return result


def contains(ranges: list[tuple[int, int]], number: int) -> bool:
    first = 0
    last = len(ranges) - 1
    while first <= last:
        middle = (first + last) // 2
        low, high = ranges[middle]
        if number < low:
            last = middle - 1
        elif number > high:
            first = middle + 1
        else:
            return True
    return False


def format_address(number: int) -> str:
    return f"{number >> 24}.{(number >> 16) & 255}.{(number >> 8) & 255}.{number & 255}"


def format_addresses(ranges: list[tuple[int, int]]) -> str:
    if ranges == ALL_ADDRESSES:
        return "any"
    parts: list[str] = []
    for low, high in ranges:
        text = format_address(low)
        if high > low:
            text += "-" + format_address(high)
        parts.append(text)
    return " ".join(parts)


def format_ports(protocol: str, ranges: list[tuple[int, int]], start: int) -> list[str]:
    """The parts for one protocol, whose port 0 has the number `start`."""
    parts: list[str] = []
    for low, high in intersection(ranges, [(start, start + PORTS - 1)]):
        first = low - start
        last = high - start
        if first == 0 and last == PORTS - 1:
            parts.append(protocol)
        elif first == last:
            parts.append(f"{protocol}/{first}")
        else:
            parts.append(f"{protocol}/{first}-{last}")
    return parts


def format_services(ranges: list[tuple[int, int]]) -> str:
    if ranges == ALL_SERVICES:
        return "any"
    parts = format_ports("tcp", ranges, 0) + format_ports("udp", ranges, UDP)
    if contains(ranges, ICMP):
        parts.append("icmp")
    return " ".join(parts)
