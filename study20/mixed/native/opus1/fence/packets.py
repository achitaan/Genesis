"""The packets of the test command, and the rule that decides them."""
from errors import CheckFailed
from items import parse_address, parse_service
from names import Rule
from sets import contains
from textfiles import read_file, words_of


class Packet:
    def __init__(self, line: int, source: int, target: int, service: int) -> None:
        self.line = line
        self.source = source
        self.target = target
        self.service = service


def read_packets(path: str) -> list[Packet]:
    packets: list[Packet] = []
    wrong: list[str] = []
    for index, line in enumerate(read_file(path).split("\n")):
        words = words_of(line)
        if len(words) == 0:
            continue
        packet = Packet(index + 1, -1, -1, -1)
        if len(words) == 3:
            packet.source = parse_address(words[0])
            packet.target = parse_address(words[1])
            packet.service = parse_service(words[2])
        if packet.source < 0 or packet.target < 0 or packet.service < 0:
            wrong.append(path + ":" + str(index + 1) + ": bad packet")
        else:
            packets.append(packet)
    if len(wrong) > 0:
        raise CheckFailed("\n".join(wrong))
    return packets


def deciding_rule(rules: list[Rule], packet: Packet) -> int:
    """The index of the first rule that contains the packet, or -1."""
    for index, rule in enumerate(rules):
        if (contains(rule.sources, packet.source) and contains(rule.targets, packet.target)
                and contains(rule.services, packet.service)):
            return index
    return -1
