"""Addresses, services and names as they are written.

Addresses are the numbers 0 to 2**32-1. Services are numbered too: tcp
port N is N, udp port N is UDP_BASE+N, and icmp comes last.
"""

DIGITS = "0123456789"
LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
NAME_CHARS = LETTERS + DIGITS + "-_"
RESERVED = ["any", "tcp", "udp", "icmp", "log"]

MAX_ADDRESS = 4294967295
MAX_PORT = 65535
UDP_BASE = 65536
ICMP = 131072


class Item:
    """One part of an item list: a name, or a range given directly."""

    def __init__(self, negated: bool, name: str, low: int, high: int):
        self.negated = negated
        self.name = name
        self.low = low
        self.high = high


def is_name(word: str) -> bool:
    if word == "" or word[0] not in LETTERS or word in RESERVED:
        return False
    for ch in word:
        if ch not in NAME_CHARS:
            return False
    return True


def parse_number(word: str, limit: int) -> int:
    """The number, or -1 if it is not decimal, too large or has extra zeros."""
    if word == "" or len(word) > 10:
        return -1
    for ch in word:
        if ch not in DIGITS:
            return -1
    if len(word) > 1 and word[0] == "0":
        return -1
    value = int(word)
    if value > limit:
        return -1
    return value


def parse_address(word: str) -> int:
    parts = word.split(".")
    if len(parts) != 4:
        return -1
    value = 0
    for part in parts:
        number = parse_number(part, 255)
        if number < 0:
            return -1
        value = value * 256 + number
    return value


def address_text(value: int) -> str:
    return (str(value // 16777216) + "." + str(value // 65536 % 256) + "."
            + str(value // 256 % 256) + "." + str(value % 256))


def address_range(word: str) -> list[int]:
    """[first, last] of an address, block, range or any; empty if it is none."""
    if word == "any":
        return [0, MAX_ADDRESS]
    if "/" in word:
        parts = word.split("/")
        if len(parts) != 2:
            return []
        first = parse_address(parts[0])
        bits = parse_number(parts[1], 32)
        if first < 0 or bits < 0:
            return []
        size = 1 << (32 - bits)
        if first % size != 0:
            return []
        return [first, first + size - 1]
    if "-" in word:
        parts = word.split("-")
        if len(parts) != 2:
            return []
        first = parse_address(parts[0])
        last = parse_address(parts[1])
        if first < 0 or last < first:
            return []
        return [first, last]
    value = parse_address(word)
    if value < 0:
        return []
    return [value, value]


def service_range(word: str) -> list[int]:
    if word == "any":
        return [0, ICMP]
    if word == "icmp":
        return [ICMP, ICMP]
    parts = word.split("/")
    if parts[0] != "tcp" and parts[0] != "udp":
        return []
    base = 0 if parts[0] == "tcp" else UDP_BASE
    if len(parts) == 1:
        return [base, base + MAX_PORT]
    if len(parts) != 2:
        return []
    ports = parts[1].split("-")
    if len(ports) > 2:
        return []
    first = parse_number(ports[0], MAX_PORT)
    last = parse_number(ports[-1], MAX_PORT)
    if first < 0 or last < first:
        return []
    return [base + first, base + last]


def parse_item(word: str, group: str) -> list[Item]:
    """The item in a list of the group "address" or "service"; empty if bad."""
    negated = word.startswith("!")
    if negated:
        word = word[1:]
    if is_name(word):
        return [Item(negated, word, 0, 0)]
    found: list[int] = []
    if group == "address":
        found = address_range(word)
    else:
        found = service_range(word)
    if len(found) == 0:
        return []
    return [Item(negated, "", found[0], found[1])]
