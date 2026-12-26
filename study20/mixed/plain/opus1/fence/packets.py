"""Reads files of packets."""
from typing import NamedTuple

from errors import ContentError
from items import parse_address, parse_single_service
from reader import read_text, split_lines


class Packet(NamedTuple):
    line: int
    source: int
    target: int
    service: int


def read_packets(path):
    """Raise OSError if the file cannot be read, ContentError if it is wrong."""
    packets, errors = [], []
    for line, parts in split_lines(read_text(path)):
        try:
            source, target, service = parts
            packets.append(Packet(line, parse_address(source),
                                  parse_address(target),
                                  parse_single_service(service)))
        except ValueError:
            errors.append(f"{path}:{line}: bad packet")
    if errors:
        raise ContentError(errors)
    return packets
