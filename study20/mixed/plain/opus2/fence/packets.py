"""Reads files with packets to test."""

from dataclasses import dataclass

from items import parse_address, parse_service
from reader import split_line


class PacketErrors(Exception):
    """Lines that are not packets: lines holds the messages to print."""

    def __init__(self, lines):
        super().__init__()
        self.lines = lines


@dataclass
class Packet:
    line: int
    texts: list    # source, target and service as written
    source: int
    target: int
    service: int


def read_packets(name):
    with open(name, encoding="utf-8", errors="surrogateescape", newline="") as file:
        lines = file.read().replace("\r\n", "\n").split("\n")
    packets = []
    errors = []
    for number, text in enumerate(lines, 1):
        parts = split_line(text)
        if not parts:
            continue
        values = []
        if len(parts) == 3:
            values = [parse_address(parts[0]), parse_address(parts[1]), parse_service(parts[2])]
        if not values or None in values:
            errors.append("%s:%d: bad packet" % (name, number))
        else:
            packets.append(Packet(number, parts, *values))
    if errors:
        raise PacketErrors(errors)
    return packets
