"""The test command and the file of packets that it reads."""

from checks import Meaning
from formats import flag_field, number_field, string_field
from intervals import contains
from items import address_text, parse_address, service_range
from loader import split_line
from report import Report


class Packet:
    def __init__(self, line: int, source: int, target: int, service: int, text: str):
        self.line = line
        self.source = source
        self.target = target
        self.service = service
        self.service_text = text


def parse_packet(words: list[str], line: int) -> list[Packet]:
    """The packet of a line, in a list that is empty if the line is wrong."""
    if len(words) != 3:
        return []
    source = parse_address(words[0])
    target = parse_address(words[1])
    text = words[2]
    single = text == "icmp" or ((text.startswith("tcp/") or text.startswith("udp/"))
                                and "-" not in text)
    if source < 0 or target < 0 or not single:
        return []
    found = service_range(text)
    if len(found) == 0:
        return []
    return [Packet(line, source, target, found[0], text)]


def parse_packets(path: str, lines: list[str], wrong: list[str]) -> list[Packet]:
    packets: list[Packet] = []
    for index in range(len(lines)):
        words = split_line(lines[index])
        if len(words) == 0:
            continue
        packet = parse_packet(words, index + 1)
        if len(packet) == 0:
            wrong.append(path + ":" + str(index + 1) + ": bad packet")
        else:
            packets.append(packet[0])
    return packets


def run_tests(meaning: Meaning, policy: str, packets: list[Packet]) -> Report:
    report = Report(["line", "action", "source", "target", "service", "by", "log"])
    allowed = 0
    logged = 0
    for packet in packets:
        action = meaning.policies[policy].default
        by = "default"
        log = False
        for index in meaning.expanded[policy]:
            checked = meaning.checked[index]
            if (contains(checked.sources, packet.source)
                    and contains(checked.targets, packet.target)
                    and contains(checked.services, packet.service)):
                action = checked.rule.action
                by = checked.rule.place.text()
                log = checked.rule.log
                break
        if action == "allow":
            allowed += 1
        if log:
            logged += 1
        source = address_text(packet.source)
        target = address_text(packet.target)
        option = " log" if log else ""
        report.text.append(str(packet.line) + ": " + action + " " + source + " -> " + target
                           + " : " + packet.service_text + " by " + by + option)
        report.rows.append([
            number_field("line", packet.line), string_field("action", action),
            string_field("source", source), string_field("target", target),
            string_field("service", packet.service_text), string_field("by", by),
            flag_field("log", log)])
    report.text.append(str(len(packets)) + " packets, " + str(allowed) + " allowed, "
                       + str(len(packets) - allowed) + " denied, " + str(logged) + " logged")
    return report
