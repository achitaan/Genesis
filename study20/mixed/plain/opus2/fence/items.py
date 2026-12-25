"""Address and service items: how they are written and which numbers they stand for.

Addresses are numbers of 32 bits. Services are numbered through: the tcp ports, then the udp
ports, then icmp.
"""

import re
from bisect import bisect_right

NAME = re.compile(r"(?!(?:any|tcp|udp|icmp|log)\Z)[A-Za-z][A-Za-z0-9_-]*")
NUMBER = "(0|[1-9][0-9]{0,4})"

ADDRESS, SERVICE, POLICY = "address", "service", "policy"

PORTS = 65536
ICMP = 2 * PORTS
PROTOCOLS = (("tcp", 0), ("udp", PORTS))
FULL = {ADDRESS: (0, 2 ** 32 - 1), SERVICE: (0, ICMP)}


def is_name(text):
    return NAME.fullmatch(text) is not None


# ---- reading: these functions return a range, or None if the text is not such an item ----

def parse_literal(group, text):
    """The range of an item that is not a name."""
    if text == "any":
        return FULL[group]
    return parse_addresses(text) if group == ADDRESS else parse_services(text)


def parse_address(text):
    match = re.fullmatch(r"\.".join([NUMBER] * 4), text)
    if not match or any(int(part) > 255 for part in match.groups()):
        return None
    return int.from_bytes(map(int, match.groups()), "big")


def parse_addresses(text):
    if "/" in text:
        start, _, prefix = text.partition("/")
        first = parse_address(start)
        if first is None or not re.fullmatch(NUMBER, prefix) or int(prefix) > 32:
            return None
        size = 1 << 32 - int(prefix)
        return (first, first + size - 1) if first % size == 0 else None
    start, dash, end = text.partition("-")
    first = parse_address(start)
    last = parse_address(end) if dash else first
    if first is None or last is None or first > last:
        return None
    return first, last


def parse_services(text):
    if text == "icmp":
        return ICMP, ICMP
    protocol, slash, ports = text.partition("/")
    base = dict(PROTOCOLS).get(protocol)
    if base is None:
        return None
    if not slash:
        return base, base + PORTS - 1
    match = re.fullmatch(NUMBER + "(?:-" + NUMBER + ")?", ports)
    if not match:
        return None
    first = int(match[1])
    last = first if match[2] is None else int(match[2])
    return (base + first, base + last) if first <= last < PORTS else None


def parse_service(text):
    """The number of a single service: tcp/N, udp/N or icmp."""
    if "-" in text or text in ("tcp", "udp"):
        return None
    numbers = parse_services(text)
    return numbers and numbers[0]


# ---- writing ----

def set_text(group, ranges):
    if ranges == [FULL[group]]:
        return "any"
    return " ".join(addresses_text(ranges) if group == ADDRESS else services_text(ranges))


def address_text(number):
    return ".".join(map(str, number.to_bytes(4, "big")))


def addresses_text(ranges):
    return [address_text(first) if first == last
            else address_text(first) + "-" + address_text(last) for first, last in ranges]


def services_text(ranges):
    texts = []
    for protocol, base in PROTOCOLS:
        for first, last in ranges:
            first = max(first - base, 0)
            last = min(last - base, PORTS - 1)
            if (first, last) == (0, PORTS - 1):
                texts.append(protocol)
            elif first == last:
                texts.append("%s/%d" % (protocol, first))
            elif first < last:
                texts.append("%s/%d-%d" % (protocol, first, last))
    if ranges and ranges[-1][1] == ICMP:
        texts.append("icmp")
    return texts


def contains(ranges, number):
    index = bisect_right(ranges, (number, FULL[ADDRESS][1])) - 1
    return index >= 0 and ranges[index][1] >= number
