"""The packets to test."""

import sets
from errors import Rejected, Unusable
from items import ICMP, parse_address, service_ranges
from textfile import numbered_parts, read_lines


class Packet:
    def __init__(self, line, source, target, service, words):
        self.line = line
        self.point = (source, target, service)
        self.words = words

    def matches(self, box):
        return all(sets.contains(side, value)
                   for side, value in zip(box, self.point))


def parse_packet(line, parts):
    if len(parts) != 3:
        return None
    source, target = parse_address(parts[0]), parse_address(parts[1])
    ranges = service_ranges(parts[2])
    if (source is None or target is None or ranges is None
            or parts[2] == "any" or ranges[0][0] != ranges[0][1]
            or ("-" in parts[2])):
        return None
    service = ranges[0][0]
    if service > ICMP:
        return None
    return Packet(line, source, target, service, parts)


def read_packets(path):
    try:
        lines = read_lines(path)
    except (OSError, ValueError) as error:
        raise Unusable("cannot read %s: %s" % (path, error))
    packets, bad = [], []
    for line, parts in numbered_parts(lines):
        packet = parse_packet(line, parts)
        if packet is None:
            bad.append("%s:%d: bad packet" % (path, line))
        else:
            packets.append(packet)
    if bad:
        raise Rejected(bad)
    return packets
