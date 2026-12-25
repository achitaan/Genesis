"""Reading the packets and deciding what happens to them."""
import sets
from items import service_range, single_address
from loader import parts_of
from report import Verdict


def parse_packet(number, parts):
    """The packet as an undecided verdict, or None."""
    if len(parts) != 3:
        return None
    source = single_address(parts[0])
    target = single_address(parts[1])
    service = parts[2]
    if source < 0 or target < 0:
        return None
    if service != "icmp" and (not ("/" in service) or "-" in service):
        return None
    if service_range(service) is None:
        return None
    return Verdict(number, "", source, target, service, "", False)


def read_packets(name, text):
    """The packets and the lines that report the wrong ones."""
    packets = []
    errors = []
    number = 0
    for line in text.split("\n"):
        number += 1
        parts = parts_of(line)
        if len(parts) == 0:
            continue
        packet = parse_packet(number, parts)
        if packet is None:
            errors.append(name + ":" + str(number) + ": bad packet")
        else:
            packets.append(packet)
    return packets, errors


def decide(packet, rules, default):
    service = service_range(packet.service)[0]
    for rule in rules:
        if (sets.contains(rule.services, service)
                and sets.contains(rule.sources, packet.source)
                and sets.contains(rule.targets, packet.target)):
            packet.action = rule.line.action
            packet.by = rule.line.place
            packet.log = rule.line.log
            return
    packet.action = default
    packet.by = "default"
