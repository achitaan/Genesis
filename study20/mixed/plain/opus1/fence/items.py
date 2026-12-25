"""Items of address and service lists, and how sets of them are written.

An address is a number of 32 bits. Services are numbered too: first the tcp
ports, then the udp ports, then icmp."""
import re
from dataclasses import dataclass

ALL_ADDRESSES = (0, 2**32 - 1)
PORTS = 2**16
PROTOCOL_START = {"tcp": 0, "udp": PORTS}
ICMP = 2 * PORTS
ALL_SERVICES = (0, ICMP)

RESERVED = {"any", "tcp", "udp", "icmp", "log"}
NUMBER = "(0|[1-9][0-9]*)"


@dataclass
class Item:
    """Either a name or a range of numbers."""
    negated: bool
    name: str | None = None
    range: tuple[int, int] | None = None


def is_name(text):
    return bool(re.fullmatch("[A-Za-z][A-Za-z0-9_-]*", text)
                and text not in RESERVED)


def parse_item(text, parse_range):
    """Read an item; `parse_range` is parse_addresses or parse_services.
    Raise ValueError if it is a bad one."""
    negated = text.startswith("!")
    text = text[negated:]
    if is_name(text):
        return Item(negated, name=text)
    return Item(negated, range=parse_range(text))


def require(condition, text):
    if not condition:
        raise ValueError(text)


# ----------------------------------------------------------- addresses

def parse_address(text):
    match = re.fullmatch(r"\.".join([NUMBER] * 4), text)
    require(match, text)
    result = 0
    for group in match.groups():
        require(len(group) <= 3 and int(group) <= 255, text)
        result = result * 256 + int(group)
    return result


def parse_addresses(text):
    if text == "any":
        return ALL_ADDRESSES
    if "/" in text:
        start, _, bits = text.partition("/")
        first = parse_address(start)
        require(re.fullmatch("[1-2]?[0-9]|3[0-2]", bits), text)
        size = 2 ** (32 - int(bits))
        require(first % size == 0, text)
        return first, first + size - 1
    start, dash, end = text.partition("-")
    first = parse_address(start)
    last = parse_address(end) if dash else first
    require(first <= last, text)
    return first, last


def address_text(address):
    return ".".join(str(address >> shift & 255) for shift in (24, 16, 8, 0))


def addresses_text(numbers):
    if numbers == [ALL_ADDRESSES]:
        return "any"
    return " ".join(range_text(first, last, address_text)
                    for first, last in numbers)


def range_text(first, last, number_text=str):
    if first == last:
        return number_text(first)
    return f"{number_text(first)}-{number_text(last)}"


# ------------------------------------------------------------ services

def parse_port(text):
    require(re.fullmatch(NUMBER, text) and len(text) <= 5
            and int(text) < PORTS, text)
    return int(text)


def parse_services(text):
    if text == "any":
        return ALL_SERVICES
    if text == "icmp":
        return ICMP, ICMP
    protocol, slash, ports = text.partition("/")
    require(protocol in PROTOCOL_START, text)
    start = PROTOCOL_START[protocol]
    if not slash:
        return start, start + PORTS - 1
    low, dash, high = ports.partition("-")
    first = parse_port(low)
    last = parse_port(high) if dash else first
    require(first <= last, text)
    return start + first, start + last


def parse_single_service(text):
    """A service of a packet: tcp/N, udp/N or icmp."""
    require(text == "icmp" or ("/" in text and "-" not in text), text)
    return parse_services(text)[0]


def services_text(numbers):
    if numbers == [ALL_SERVICES]:
        return "any"
    parts = []
    for protocol, start in PROTOCOL_START.items():
        for first, last in numbers:
            low = max(first - start, 0)
            high = min(last - start, PORTS - 1)
            if (low, high) == (0, PORTS - 1):
                parts.append(protocol)
            elif low <= high:
                parts.append(f"{protocol}/{range_text(low, high)}")
    if numbers and numbers[-1][1] == ICMP:
        parts.append("icmp")
    return " ".join(parts)
