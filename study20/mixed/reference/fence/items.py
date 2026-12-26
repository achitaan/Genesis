"""Addresses and services: from text to number ranges and back.

A service is a number too: tcp ports come first, then udp ports, then icmp.
"""
import re

import ranges

ADDRESS = "address"
SERVICE = "service"

RESERVED = {"any", "tcp", "udp", "icmp", "log"}
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
NUMBER = re.compile(r"0|[1-9][0-9]*")

PORTS = 65536
OFFSETS = {"tcp": 0, "udp": PORTS}
ICMP = 2 * PORTS
FULL = {ADDRESS: ((0, 2 ** 32 - 1),), SERVICE: ((0, ICMP),)}


def is_name(text):
    return bool(NAME.fullmatch(text)) and text not in RESERVED


def _number(text, highest):
    if NUMBER.fullmatch(text) and len(text) <= 5 and int(text) <= highest:
        return int(text)
    return None


def parse_address(text):
    """A single address as a number, or None."""
    parts = [_number(p, 255) for p in text.split(".")]
    if len(parts) != 4 or None in parts:
        return None
    value = 0
    for part in parts:
        value = value * 256 + part
    return value


def _pair(first, last):
    if first is None or last is None or first > last:
        return None
    return (first, last)


def _parse_addresses(text):
    if "/" in text:
        base, _, bits = text.partition("/")
        first, length = parse_address(base), _number(bits, 32)
        if first is None or length is None:
            return None
        size = 2 ** (32 - length)
        return (first, first + size - 1) if first % size == 0 else None
    first, dash, last = text.partition("-")
    return _pair(parse_address(first), parse_address(last if dash else first))


def _parse_services(text):
    if text == "icmp":
        return (ICMP, ICMP)
    protocol, slash, ports = text.partition("/")
    if protocol not in OFFSETS:
        return None
    first, dash, last = ports.partition("-")
    if slash:
        pair = _pair(_number(first, PORTS - 1), _number(last if dash else first, PORTS - 1))
    else:
        pair = (0, PORTS - 1)
    return pair and (pair[0] + OFFSETS[protocol], pair[1] + OFFSETS[protocol])


def parse_literal(kind, text):
    """The (first, last) range of an item that is not a name, or None if it is wrong."""
    if text == "any":
        return FULL[kind][0]
    return _parse_addresses(text) if kind == ADDRESS else _parse_services(text)


def parse_packet(source, target, service):
    """The packet as three numbers, or None."""
    pair = None if service in ("tcp", "udp") or "-" in service else _parse_services(service)
    numbers = (parse_address(source), parse_address(target), pair and pair[0])
    return None if None in numbers else numbers


def _show_address(value):
    return ".".join(str(value >> shift & 255) for shift in (24, 16, 8, 0))


def _show_range(first, last, show):
    return show(first) if first == last else f"{show(first)}-{show(last)}"


def show_set(kind, found):
    """A list of texts that describes the set."""
    if found == FULL[kind]:
        return ["any"]
    if kind == ADDRESS:
        return [_show_range(a, b, _show_address) for a, b in found]
    texts = []
    for protocol, offset in OFFSETS.items():
        for a, b in ranges.intersect(found, ((offset, offset + PORTS - 1),)):
            whole = b - a == PORTS - 1
            texts.append(protocol if whole
                         else f"{protocol}/{_show_range(a - offset, b - offset, str)}")
    return texts + (["icmp"] if ranges.contains(found, ICMP) else [])
