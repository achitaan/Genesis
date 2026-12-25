"""The audit command: rules and definitions without any effect."""

from checks import Checked, Meaning, names_of
from formats import Field, list_field, number_field, string_field
from graph import reachable
from intervals import intersect, subtract
from model import Definition
from report import Report


class Box:
    """All packets with a source, a target and a service from three sets."""

    def __init__(self, sources: list[tuple[int, int]], targets: list[tuple[int, int]],
                 services: list[tuple[int, int]]):
        self.sources = sources
        self.targets = targets
        self.services = services


def take_away(box: Box, rule: Checked, rest: list[Box]) -> bool:
    """Adds to rest what the rule leaves of the box; true if it takes any."""
    sources = intersect(box.sources, rule.sources)
    targets = intersect(box.targets, rule.targets)
    services = intersect(box.services, rule.services)
    if len(sources) == 0 or len(targets) == 0 or len(services) == 0:
        rest.append(box)
        return False
    outside = subtract(box.sources, rule.sources)
    if len(outside) > 0:
        rest.append(Box(outside, box.targets, box.services))
    outside = subtract(box.targets, rule.targets)
    if len(outside) > 0:
        rest.append(Box(sources, outside, box.services))
    outside = subtract(box.services, rule.services)
    if len(outside) > 0:
        rest.append(Box(sources, targets, outside))
    return True


def deciders(meaning: Meaning, rules: list[int], position: int) -> list[int]:
    """The numbers of the rules that leave nothing of a rule, or nothing."""
    checked = meaning.checked[rules[position]]
    left = [Box(checked.sources, checked.targets, checked.services)]
    numbers: list[int] = []
    for earlier in range(position):
        rule = meaning.checked[rules[earlier]]
        rest: list[Box] = []
        takes = False
        for box in left:
            if take_away(box, rule, rest):
                takes = True
        if takes:
            numbers.append(earlier + 1)
        left = rest
        if len(left) == 0:
            return numbers
    return []


def dead_rules(meaning: Meaning, policy: str, report: Report) -> None:
    rules = meaning.expanded[policy]
    for position in range(len(rules)):
        numbers = deciders(meaning, rules, position)
        if len(numbers) == 0:
            continue
        rule = meaning.checked[rules[position]].rule
        kind = "redundant"
        for number in numbers:
            if meaning.checked[rules[number - 1]].rule.action != rule.action:
                kind = "shadowed"
        place = rule.place.text()
        report.text.append(str(position + 1) + ". " + place + " " + kind + " by "
                           + ", ".join([str(n) for n in numbers]))
        report.rows.append([
            string_field("kind", kind), number_field("number", position + 1),
            string_field("place", place), list_field("by", numbers),
            string_field("group", ""), string_field("name", "")])


def used_names(start: list[str], group: dict[str, Definition]) -> set[str]:
    edges: dict[str, list[str]] = {}
    for name in group:
        edges[name] = names_of(group[name].items)
    return reachable(start, edges)


def unused_definitions(meaning: Meaning, policy: str, report: Report) -> None:
    uses: dict[str, list[str]] = {}
    for name in meaning.policies:
        uses[name] = [line.used for line in meaning.policies[name].lines if line.used != ""]
    policies = reachable([policy], uses)
    addresses: list[str] = []
    services: list[str] = []
    for name in policies:
        for line in meaning.policies[name].lines:
            addresses.extend(names_of(line.sources))
            addresses.extend(names_of(line.targets))
            services.extend(names_of(line.services))
    used = {
        "address": used_names(addresses, meaning.addresses),
        "service": used_names(services, meaning.services),
        "policy": policies,
    }
    unused: list[tuple[int, int, str, str, str]] = []
    for group in ["address", "service", "policy"]:
        definitions = meaning.group(group)
        for name in definitions:
            if name not in used[group]:
                place = definitions[name].place
                unused.append((place.file, place.line, place.text(), group, name))
    for entry in sorted(unused):
        report.text.append(entry[2] + " unused " + entry[3] + " " + entry[4])
        report.rows.append([
            string_field("kind", "unused"), number_field("number", 0),
            string_field("place", entry[2]), list_field("by", []),
            string_field("group", entry[3]), string_field("name", entry[4])])


def audit(meaning: Meaning, policy: str) -> Report:
    report = Report(["kind", "number", "place", "by", "group", "name"])
    dead_rules(meaning, policy, report)
    unused_definitions(meaning, policy, report)
    findings = len(report.text)
    report.text.append(str(len(meaning.expanded[policy])) + " rules, " + str(findings)
                       + " findings")
    if findings > 0:
        report.status = 3
    return report
