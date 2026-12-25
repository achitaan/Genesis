"""The kinds of item, and how sets of them are written.

Addresses are the numbers 0 to 2**32-1. Services are numbered with the tcp
ports first, then the udp ports, then icmp.
"""
import re

import sets

NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
RESERVED = ("any", "tcp", "udp", "icmp", "log")

ALL_ADDRESSES = ((0, 2 ** 32 - 1),)
UDP = 65536
ICMP = 2 * 65536
ALL_SERVICES = ((0, ICMP),)
PORT_BASE = {"tcp": 0, "udp": UDP}

_NUMBER = r"(?:0|[1-9][0-9]{0,9})"
_ADDRESS = r"{0}\.{0}\.{0}\.{0}".format(_NUMBER)


def is_name(text):
    return bool(NAME.fullmatch(text)) and text not in RESERVED


def parse_address(text):
    """The number of a single address, or None."""
    if not re.fullmatch(_ADDRESS, text):
        return None
    value = 0
    for part in text.split("."):
        if int(part) > 255:
            return None
        value = value * 256 + int(part)
    return value


def address_item(text):
    """A set of addresses, a name (str), or None if this is no item."""
    if text == "any":
        return ALL_ADDRESSES
    if is_name(text):
        return text
    if "/" in text:
        start, _, bits = text.partition("/")
        first = parse_address(start)
        if (first is None or not re.fullmatch(_NUMBER, bits)
                or int(bits) > 32):
            return None
        size = 1 << (32 - int(bits))
        return None if first % size else ((first, first + size - 1),)
    start, dash, end = text.partition("-")
    first = parse_address(start)
    last = parse_address(end) if dash else first
    if first is None or last is None or first > last:
        return None
    return ((first, last),)


def service_item(text):
    """A set of services, a name (str), or None if this is no item."""
    if text == "any":
        return ALL_SERVICES
    if text == "icmp":
        return ((ICMP, ICMP),)
    if text in PORT_BASE:
        return ((PORT_BASE[text], PORT_BASE[text] + 65535),)
    if is_name(text):
        return text
    match = re.fullmatch(r"(tcp|udp)/({0})(?:-({0}))?".format(_NUMBER), text)
    if not match:
        return None
    first = int(match[2])
    last = first if match[3] is None else int(match[3])
    if not first <= last <= 65535:
        return None
    base = PORT_BASE[match[1]]
    return ((base + first, base + last),)


PARSERS = {"address": address_item, "service": service_item}


def format_address(value):
    return "%d.%d.%d.%d" % (value >> 24, value >> 16 & 255,
                            value >> 8 & 255, value & 255)


def format_addresses(value):
    if value == ALL_ADDRESSES:
        return "any"
    return " ".join(
        format_address(a) if a == b
        else format_address(a) + "-" + format_address(b)
        for a, b in value)


def format_services(value):
    if value == ALL_SERVICES:
        return "any"
    words = []
    for protocol, base in PORT_BASE.items():
        for a, b in sets.intersect(value, ((base, base + 65535),)):
            if (a, b) == (base, base + 65535):
                words.append(protocol)
            elif a == b:
                words.append("%s/%d" % (protocol, a - base))
            else:
                words.append("%s/%d-%d" % (protocol, a - base, b - base))
    if sets.contains(value, ICMP):
        words.append("icmp")
    return " ".join(words)
