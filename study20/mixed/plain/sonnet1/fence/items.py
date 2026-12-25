"""Addresses, services and the items that stand for them.

Addresses are the numbers 0 to 2**32-1. Services share one line of numbers:
tcp ports, then udp ports, then icmp.
"""

import re

import sets

ACTIONS = ("allow", "deny")
RESERVED = ("any", "tcp", "udp", "icmp", "log")
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
NUMBER = re.compile(r"0|[1-9][0-9]{0,9}")

UDP = 65536
ICMP = 131072
ALL_ADDRESSES = ((0, 2 ** 32 - 1),)
ALL_SERVICES = ((0, ICMP),)
PROTOCOLS = {"tcp": 0, "udp": UDP}


def is_name(word):
    return bool(NAME.fullmatch(word)) and word not in RESERVED


def number(word, high):
    if NUMBER.fullmatch(word) and int(word) <= high:
        return int(word)
    return None


def parse_address(word):
    parts = word.split(".")
    if len(parts) != 4:
        return None
    value = 0
    for part in parts:
        byte = number(part, 255)
        if byte is None:
            return None
        value = value * 256 + byte
    return value


def address_ranges(word):
    """The ranges of an address item that is not a name, or None."""
    if word == "any":
        return ALL_ADDRESSES
    if "/" in word:
        base, _, length = word.partition("/")
        first, bits = parse_address(base), number(length, 32)
        if first is None or bits is None:
            return None
        size = 1 << (32 - bits)
        return ((first, first + size - 1),) if first % size == 0 else None
    low, dash, high = word.partition("-")
    first = parse_address(low)
    last = parse_address(high) if dash else first
    if first is None or last is None or first > last:
        return None
    return ((first, last),)


def service_ranges(word):
    """The ranges of a service item that is not a name, or None."""
    if word == "any":
        return ALL_SERVICES
    if word == "icmp":
        return ((ICMP, ICMP),)
    protocol, slash, ports = word.partition("/")
    if protocol not in PROTOCOLS:
        return None
    base = PROTOCOLS[protocol]
    if not slash:
        return ((base, base + 65535),)
    low, dash, high = ports.partition("-")
    first = number(low, 65535)
    last = number(high, 65535) if dash else first
    if first is None or last is None or first > last:
        return None
    return ((base + first, base + last),)


class Item:
    def __init__(self, negated, name, ranges):
        self.negated = negated
        self.name = name      # None unless the item is a name
        self.ranges = ranges  # None if it is


def parse_item(word, ranges_of):
    """An Item, or None; ranges_of is address_ranges or service_ranges."""
    negated = word.startswith("!")
    body = word[1:] if negated else word
    if is_name(body):
        return Item(negated, body, None)
    ranges = ranges_of(body)
    return None if ranges is None else Item(negated, None, ranges)


def evaluate(items, definitions):
    """The set of a list of items; definitions maps names to sets."""
    wanted = {False: [], True: []}
    for item in items:
        ranges = item.ranges if item.name is None else definitions[item.name]
        wanted[item.negated].append(ranges)
    return sets.difference(sets.union(wanted[False]),
                           sets.union(wanted[True]))


def format_address(value):
    return ".".join(str((value >> shift) & 255) for shift in (24, 16, 8, 0))


def format_addresses(ranges):
    if ranges == ALL_ADDRESSES:
        return "any"
    return " ".join(
        format_address(a) if a == b
        else "%s-%s" % (format_address(a), format_address(b))
        for a, b in ranges)


def format_services(ranges):
    if ranges == ALL_SERVICES:
        return "any"
    words = []
    for protocol, base in PROTOCOLS.items():
        for first, last in sets.intersection(ranges, ((base, base + 65535),)):
            first, last = first - base, last - base
            if (first, last) == (0, 65535):
                words.append(protocol)
            elif first == last:
                words.append("%s/%d" % (protocol, first))
            else:
                words.append("%s/%d-%d" % (protocol, first, last))
    if sets.contains(ranges, ICMP):
        words.append("icmp")
    return " ".join(words)
