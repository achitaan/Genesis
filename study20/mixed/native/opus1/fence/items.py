"""Addresses and services as they are written, and as numbers.

An address is a number of 32 bits. The services stand in one row: the tcp ports, then the
udp ports, then icmp.
"""
from sets import Range

ADDRESS = "address"
SERVICE = "service"
POLICY = "policy"

LAST_ADDRESS = (1 << 32) - 1
PORTS = 65536
ICMP = 2 * PORTS
RESERVED = ["any", "tcp", "udp", "icmp", "log"]


class Item:
    """One part of an item list: ranges, or a name to look up."""

    def __init__(self, negated: bool, name: str, ranges: list[Range]) -> None:
        self.negated = negated
        self.name = name  # empty if the ranges count
        self.ranges = ranges


def is_name(word: str) -> bool:
    if word == "" or word in RESERVED:
        return False
    for index, ch in enumerate(word):
        letter = "a" <= ch <= "z" or "A" <= ch <= "Z"
        if not letter and (index == 0 or not ("0" <= ch <= "9" or ch == "-" or ch == "_")):
            return False
    return True


def parse_number(word: str, highest: int) -> int:
    """A decimal number without unnecessary zeros, or -1."""
    if word == "" or len(word) > 5 or (len(word) > 1 and word[0] == "0"):
        return -1
    for ch in word:
        if ch < "0" or ch > "9":
            return -1
    number = int(word)
    return number if number <= highest else -1


def parse_address(word: str) -> int:
    """The number of a single address, or -1."""
    parts = word.split(".")
    if len(parts) != 4:
        return -1
    address = 0
    for part in parts:
        number = parse_number(part, 255)
        if number < 0:
            return -1
        address = address * 256 + number
    return address


def parse_service(word: str) -> int:
    """The number of a single service, or -1."""
    if word == "icmp":
        return ICMP
    port = parse_number(word[4:], PORTS - 1)
    if port >= 0 and word.startswith("tcp/"):
        return port
    if port >= 0 and word.startswith("udp/"):
        return PORTS + port
    return -1


def checked_range(first: int, last: int) -> list[Range]:
    if first < 0 or last < first:
        return []
    return [Range(first, last)]


def address_ranges(word: str) -> list[Range]:
    """The range of an address item that is not a name; empty if it is wrong."""
    if word == "any":
        return [Range(0, LAST_ADDRESS)]
    slash = word.find("/")
    if slash >= 0:
        first = parse_address(word[:slash])
        bits = parse_number(word[slash + 1:], 32)
        if first < 0 or bits < 0:
            return []
        size = 1 << (32 - bits)
        if first % size != 0:
            return []
        return [Range(first, first + size - 1)]
    dash = word.find("-")
    if dash >= 0:
        return checked_range(parse_address(word[:dash]), parse_address(word[dash + 1:]))
    address = parse_address(word)
    return checked_range(address, address)


def service_ranges(word: str) -> list[Range]:
    """The range of a service item that is not a name; empty if it is wrong."""
    if word == "any":
        return [Range(0, ICMP)]
    if word == "tcp":
        return [Range(0, PORTS - 1)]
    if word == "udp":
        return [Range(PORTS, ICMP - 1)]
    dash = word.find("-")
    if dash >= 0:
        # The second port belongs to the protocol that stands before the first one.
        return checked_range(parse_service(word[:dash]),
                             parse_service(word[:4] + word[dash + 1:]))
    service = parse_service(word)
    return checked_range(service, service)


def is_good_item(word: str, group: str) -> bool:
    plain = word[1:] if word.startswith("!") else word
    if is_name(plain):
        return True
    ranges = address_ranges(plain) if group == ADDRESS else service_ranges(plain)
    return len(ranges) > 0


def make_items(words: list[str], group: str) -> list[Item]:
    """The items of a list; every word must be a good item."""
    items: list[Item] = []
    for word in words:
        negated = word.startswith("!")
        plain = word[1:] if negated else word
        if is_name(plain):
            items.append(Item(negated, plain, []))
        elif group == ADDRESS:
            items.append(Item(negated, "", address_ranges(plain)))
        else:
            items.append(Item(negated, "", service_ranges(plain)))
    return items


def address_text(address: int) -> str:
    return (str(address >> 24) + "." + str((address >> 16) & 255) + "."
            + str((address >> 8) & 255) + "." + str(address & 255))


def address_set_text(ranges: list[Range]) -> str:
    texts: list[str] = []
    for item in ranges:
        if item.first == 0 and item.last == LAST_ADDRESS:
            return "any"
        text = address_text(item.first)
        if item.last > item.first:
            text += "-" + address_text(item.last)
        texts.append(text)
    return " ".join(texts)


def service_text(service: int) -> str:
    if service == ICMP:
        return "icmp"
    if service >= PORTS:
        return "udp/" + str(service - PORTS)
    return "tcp/" + str(service)


def service_set_text(ranges: list[Range]) -> str:
    texts: list[str] = []
    for item in ranges:
        if item.first == 0 and item.last == ICMP:
            return "any"
        for start, protocol in [(0, "tcp"), (PORTS, "udp")]:
            first = max(item.first, start) - start
            last = min(item.last, start + PORTS - 1) - start
            if first > last:
                continue
            if first == 0 and last == PORTS - 1:
                texts.append(protocol)
            elif first == last:
                texts.append(protocol + "/" + str(first))
            else:
                texts.append(protocol + "/" + str(first) + "-" + str(last))
        if item.last == ICMP:
            texts.append("icmp")
    return " ".join(texts)
