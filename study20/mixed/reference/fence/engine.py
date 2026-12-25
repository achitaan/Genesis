"""What a policy does: to one packet, or to all packets of a box at once."""
from dataclasses import dataclass

import ranges
from items import parse_packet
from model import Rule

DEFAULT = "default"


@dataclass(frozen=True)
class Packet:
    line: int
    texts: tuple            # source, target and service as written
    values: tuple


def read_packets(path):
    """(packets, numbers of the wrong lines)"""
    with open(path) as file:
        lines = file.read().split("\n")
    packets, wrong = [], []
    for number, line in enumerate(lines, 1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        values = parse_packet(*words) if len(words) == 3 else None
        if values is None:
            wrong.append(number)
        else:
            packets.append(Packet(number, tuple(words), values))
    return packets, wrong


def decide(chosen, packet):
    """The rule that decides a packet; the default is given as a rule too."""
    source, target, service = packet.values
    for rule in chosen.rules:
        sources, targets, services = rule.box
        if (ranges.contains(services, service) and ranges.contains(targets, target)
                and ranges.contains(sources, source)):
            return rule
    return Rule(DEFAULT, chosen.default, False, ())


def _subtract_box(box, other):
    """The parts of box that are not in other, as boxes that do not overlap."""
    parts = []
    common = []
    for axis, (mine, theirs) in enumerate(zip(box, other)):
        rest = ranges.subtract(mine, theirs)
        if rest:
            parts.append((*common, rest, *box[axis + 1:]))
        common.append(ranges.intersect(mine, theirs))
    return parts


def _overlap(box, other):
    return all(ranges.intersect(mine, theirs) for mine, theirs in zip(box, other))


def takers(box, rules):
    """Which rules decide packets of the box.

    Gives the indexes of the rules that decide at least one of its packets, and
    whether some packets are left that no rule contains.
    """
    remaining = [box]
    found = []
    for index, rule in enumerate(rules):
        touched = [part for part in remaining if _overlap(part, rule.box)]
        if touched:
            found.append(index)
            remaining = [part for part in remaining if part not in touched]
            for part in touched:
                remaining.extend(_subtract_box(part, rule.box))
    return found, bool(remaining)
