"""The words of the policy language: names, addresses and services.

A service is one number: the tcp ports, then the udp ports, then icmp.
"""

LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIGITS = "0123456789"
RESERVED = ("any", "tcp", "udp", "icmp", "log")
UDP_BASE = 65536
ICMP = 131072
ALL_ADDRESSES = (0, 4294967295)
ALL_SERVICES = (0, ICMP)


def is_name(word):
    if word == "" or word[0] not in LETTERS or word in RESERVED:
        return False
    for c in word:
        if c not in LETTERS and c not in DIGITS and c != "-" and c != "_":
            return False
    return True


def number(word, largest):
    """The value of a decimal number up to largest, or -1."""
    if word == "" or len(word) > 10:
        return -1
    for c in word:
        if c not in DIGITS:
            return -1
    if len(word) > 1 and word[0] == "0":
        return -1
    value = int(word)
    if value > largest:
        return -1
    return value


def single_address(word):
    parts = word.split(".")
    if len(parts) != 4:
        return -1
    value = 0
    for part in parts:
        byte = number(part, 255)
        if byte < 0:
            return -1
        value = value * 256 + byte
    return value


def address_range(word):
    """The range (first, last) that an address item other than a name stands for, or None."""
    if word == "any":
        return ALL_ADDRESSES
    if "/" in word:
        parts = word.split("/")
        if len(parts) != 2:
            return None
        first = single_address(parts[0])
        bits = number(parts[1], 32)
        if first < 0 or bits < 0:
            return None
        size = 1 << (32 - bits)
        if first % size != 0:
            return None
        return (first, first + size - 1)
    if "-" in word:
        parts = word.split("-")
        if len(parts) != 2:
            return None
        first = single_address(parts[0])
        last = single_address(parts[1])
        if first < 0 or last < 0 or first > last:
            return None
        return (first, last)
    value = single_address(word)
    if value < 0:
        return None
    return (value, value)


def service_range(word):
    if word == "any":
        return ALL_SERVICES
    if word == "icmp":
        return (ICMP, ICMP)
    parts = word.split("/")
    if parts[0] != "tcp" and parts[0] != "udp":
        return None
    base = 0
    if parts[0] == "udp":
        base = UDP_BASE
    if len(parts) == 1:
        return (base, base + 65535)
    if len(parts) != 2:
        return None
    ports = parts[1].split("-")
    if len(ports) > 2:
        return None
    first = number(ports[0], 65535)
    last = number(ports[-1], 65535)
    if first < 0 or last < 0 or first > last:
        return None
    return (base + first, base + last)


def item_range(word, kind):
    if kind == "address":
        return address_range(word)
    return service_range(word)


def address_text(value):
    return "%d.%d.%d.%d" % (value >> 24, (value >> 16) & 255, (value >> 8) & 255, value & 255)


def addresses_text(ranges):
    if len(ranges) == 1 and ranges[0] == ALL_ADDRESSES:
        return "any"
    words = []
    for pair in ranges:
        if pair[0] == pair[1]:
            words.append(address_text(pair[0]))
        else:
            words.append(address_text(pair[0]) + "-" + address_text(pair[1]))
    return " ".join(words)


def services_text(ranges):
    if len(ranges) == 1 and ranges[0] == ALL_SERVICES:
        return "any"
    words = []
    for protocol, base in (("tcp", 0), ("udp", UDP_BASE)):
        for pair in ranges:
            first = max(pair[0] - base, 0)
            last = min(pair[1] - base, 65535)
            if first > last:
                continue
            if first == 0 and last == 65535:
                words.append(protocol)
            elif first == last:
                words.append(protocol + "/" + str(first))
            else:
                words.append(protocol + "/" + str(first) + "-" + str(last))
    if len(ranges) > 0 and ranges[-1][1] == ICMP:
        words.append("icmp")
    return " ".join(words)
