"""Finds rules that decide nothing, and definitions that are not used."""
from items import ADDRESS, POLICY, SERVICE
from names import Names, Rule, item_names
from sets import Range, intersect, subtract
from statements import Definition, Place


class Block:
    """All packets with a source, a target and a service from three sets."""

    def __init__(self, sources: list[Range], targets: list[Range],
                 services: list[Range]) -> None:
        self.sources = sources
        self.targets = targets
        self.services = services


class Finding:
    def __init__(self, kind: str, number: int, place: Place, group: str, name: str) -> None:
        self.kind = kind
        self.number = number
        self.place = place
        self.by: list[int] = []
        self.group = group
        self.name = name


def without_rule(blocks: list[Block], rule: Rule) -> list[Block]:
    """What the rule leaves of the blocks; blocks it does not touch stay the same objects."""
    rest: list[Block] = []
    for block in blocks:
        sources = intersect(block.sources, rule.sources)
        targets = intersect(block.targets, rule.targets)
        services = intersect(block.services, rule.services)
        if len(sources) == 0 or len(targets) == 0 or len(services) == 0:
            rest.append(block)
            continue
        other_sources = subtract(block.sources, rule.sources)
        if len(other_sources) > 0:
            rest.append(Block(other_sources, block.targets, block.services))
        other_targets = subtract(block.targets, rule.targets)
        if len(other_targets) > 0:
            rest.append(Block(sources, other_targets, block.services))
        other_services = subtract(block.services, rule.services)
        if len(other_services) > 0:
            rest.append(Block(sources, targets, other_services))
    return rest


def touches(blocks: list[Block], rule: Rule) -> bool:
    for block in blocks:
        if (len(intersect(block.sources, rule.sources)) > 0
                and len(intersect(block.targets, rule.targets)) > 0
                and len(intersect(block.services, rule.services)) > 0):
            return True
    return False


def idle_rules(rules: list[Rule]) -> list[Finding]:
    findings: list[Finding] = []
    for index, rule in enumerate(rules):
        # What is left of the rule after the rules before it have decided.
        left = [Block(rule.sources, rule.targets, rule.services)]
        deciding: list[int] = []
        same_action = True
        for number, earlier in enumerate(rules[:index]):
            if not touches(left, earlier):
                continue
            left = without_rule(left, earlier)
            deciding.append(number + 1)
            if earlier.action != rule.action:
                same_action = False
            if len(left) == 0:
                break
        if len(left) == 0:
            kind = "redundant" if same_action else "shadowed"
            finding = Finding(kind, index + 1, rule.place, "", "")
            finding.by = deciding
            findings.append(finding)
    return findings


class Usage:
    """The names that a policy uses, directly or through other names."""

    def __init__(self, names: Names, policy: str) -> None:
        self.names = names
        self.addresses: set[str] = set()
        self.services: set[str] = set()
        self.policies: set[str] = set()
        self.add_policy(policy)

    def add_policy(self, name: str) -> None:
        if name in self.policies:
            return
        self.policies.add(name)
        for line in self.names.policies[name].lines:
            if line.used_policy != "":
                self.add_policy(line.used_policy)
                continue
            add_names(self.addresses, self.names.addresses,
                      item_names(line.sources + line.targets))
            add_names(self.services, self.names.services, item_names(line.services))


def add_names(used: set[str], known: dict[str, Definition], names: list[str]) -> None:
    waiting = [name for name in names]
    while len(waiting) > 0:
        name = waiting.pop()
        if name not in used:
            used.add(name)
            waiting.extend(item_names(known[name].items))


def unused_names(names: Names, policy: str) -> list[Finding]:
    usage = Usage(names, policy)
    findings: list[Finding] = []
    for definition in names.contents.addresses:
        if definition.name not in usage.addresses:
            findings.append(Finding("unused", 0, definition.place, ADDRESS, definition.name))
    for definition in names.contents.services:
        if definition.name not in usage.services:
            findings.append(Finding("unused", 0, definition.place, SERVICE, definition.name))
    for other in names.contents.policies:
        if other.name not in usage.policies:
            findings.append(Finding("unused", 0, other.place, POLICY, other.name))
    findings.sort(key=lambda f: (f.place.file_index, f.place.line))
    return findings
