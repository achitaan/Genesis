"""The rules of a policy as sets of packets."""
from checks import Checker
from model import Place, Policy
from ranges import contains, difference, intersection


class Block:
    """All packets with a source, a target and a service from three sets."""

    def __init__(self, sources: list[tuple[int, int]], targets: list[tuple[int, int]],
                 services: list[tuple[int, int]]) -> None:
        self.sources = sources
        self.targets = targets
        self.services = services

    def is_empty(self) -> bool:
        return len(self.sources) == 0 or len(self.targets) == 0 or len(self.services) == 0

    def contains(self, source: int, target: int, service: int) -> bool:
        return (contains(self.services, service) and contains(self.sources, source)
                and contains(self.targets, target))

    def common(self, other: "Block") -> "Block":
        return Block(intersection(self.sources, other.sources),
                     intersection(self.targets, other.targets),
                     intersection(self.services, other.services))

    def without(self, other: "Block") -> list["Block"]:
        """The packets that are not in the other block, as separate blocks."""
        common = self.common(other)
        if common.is_empty():
            return [self]
        parts = [Block(difference(self.sources, other.sources), self.targets, self.services),
                 Block(common.sources, difference(self.targets, other.targets), self.services),
                 Block(common.sources, common.targets, difference(self.services, other.services))]
        return [part for part in parts if not part.is_empty()]


class Rule:
    def __init__(self, number: int, action: str, block: Block, log: bool, place: Place) -> None:
        self.number = number
        self.action = action
        self.block = block
        self.log = log
        self.place = place


def add_rules(checker: Checker, policy: Policy, rules: list[Rule]) -> None:
    for line in policy.lines:
        if line.use != "":
            add_rules(checker, checker.policies[line.use], rules)
            continue
        block = Block(checker.addresses.set_of(line.sources),
                      checker.addresses.set_of(line.targets),
                      checker.services.set_of(line.services))
        rules.append(Rule(len(rules) + 1, line.action, block, line.log, line.place))


def rules_of(checker: Checker, policy: Policy) -> list[Rule]:
    """The numbered rules, with those of other policies in place of the use lines."""
    rules: list[Rule] = []
    add_rules(checker, policy, rules)
    return rules


def rules_before(rules: list[Rule], rule: Rule) -> list[Rule]:
    """The rules that decide the packets of a rule that decides none itself, otherwise nothing."""
    rest = [rule.block]
    deciding: list[Rule] = []
    for other in rules[:rule.number - 1]:
        following: list[Block] = []
        hit = False
        for block in rest:
            if block.common(other.block).is_empty():
                following.append(block)
            else:
                hit = True
                following += block.without(other.block)
        if hit:
            deciding.append(other)
        rest = following
        if len(rest) == 0:
            return deciding
    return []
