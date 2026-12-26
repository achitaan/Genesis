"""Reads names, addresses and services from single words."""
from model import ADDRESS, Item
from ranges import ALL_ADDRESSES, ALL_SERVICES, ICMP, PORTS, UDP

DIGITS = "0123456789"
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
RESERVED = ["any", "tcp", "udp", "icmp", "log"]


class BadItem(Exception):
    """The word is not what it should be."""


def split_line(line: str) -> list[str]:
    """The parts of a line without its comment."""
    comment = line.find("#")
    if comment >= 0:
        line = line[:comment]
    return [part for part in line.replace("\t", " ").split(" ") if part != ""]


def is_name(word: str) -> bool:
    if word == "" or word[0] not in LETTERS or word in RESERVED:
        return False
    for char in word:
        if char not in LETTERS and char not in DIGITS and char != "-" and char != "_":
            return False
    return True


def read_number(word: str, highest: int) -> int:
    if word == "" or len(word) > 5 or (len(word) > 1 and word[0] == "0"):
        raise BadItem()
    for char in word:
        if char not in DIGITS:
            raise BadItem()
    number = int(word)
    if number > highest:
        raise BadItem()
    return number


def read_address(word: str) -> int:
    parts = word.split(".")
    if len(parts) != 4:
        raise BadItem()
    number = 0
    for part in parts:
        number = number * 256 + read_number(part, 255)
    return number


def read_address_range(word: str) -> tuple[int, int]:
    slash = word.find("/")
    if slash >= 0:
        low = read_address(word[:slash])
        size = 1 << (32 - read_number(word[slash + 1:], 32))
        if low % size != 0:
            raise BadItem()
        return (low, low + size - 1)
    dash = word.find("-")
    if dash >= 0:
        low = read_address(word[:dash])
        high = read_address(word[dash + 1:])
        if low > high:
            raise BadItem()
        return (low, high)
    low = read_address(word)
    return (low, low)


def read_service_range(word: str) -> tuple[int, int]:
    if word == "icmp":
        return (ICMP, ICMP)
    start = 0
    if word.startswith("udp"):
        start = UDP
    elif not word.startswith("tcp"):
        raise BadItem()
    rest = word[3:]
    if rest == "":
        return (start, start + PORTS - 1)
    if rest[0] != "/":
        raise BadItem()
    ports = rest[1:]
    dash = ports.find("-")
    if dash < 0:
        port = read_number(ports, PORTS - 1)
        return (start + port, start + port)
    low = read_number(ports[:dash], PORTS - 1)
    high = read_number(ports[dash + 1:], PORTS - 1)
    if low > high:
        raise BadItem()
    return (start + low, start + high)


def read_item(word: str, group: str) -> Item:
    negated = word.startswith("!")
    plain = word[1:] if negated else word
    if is_name(plain):
        return Item(negated, plain, [])
    if group == ADDRESS:
        if plain == "any":
            return Item(negated, "", ALL_ADDRESSES)
        return Item(negated, "", [read_address_range(plain)])
    if plain == "any":
        return Item(negated, "", ALL_SERVICES)
    return Item(negated, "", [read_service_range(plain)])
