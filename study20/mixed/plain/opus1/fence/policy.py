"""The rules of one policy, with those of the policies that it uses."""
from intervals import contains, memberships
from model import Use


class RuleSet:
    def __init__(self, policy, source):
        self.policy = policy
        self.rules = expand(policy, source)

    def decide(self, source, target, service):
        """The first rule that contains the packet, or None."""
        packet = (source, target, service)
        for rule in self.rules:
            if all(map(contains, rule.sets, packet)):
                return rule
        return None

    def deciders(self):
        """For each rule, the indexes of all rules that decide at least one of
        the packets that it contains, in rising order."""
        # Packets in the same rules are alike, so it is enough to look at
        # each combination of rules once, as a bit mask.
        sources, targets, services = (
            memberships([rule.sets[part] for rule in self.rules])
            for part in range(3))
        pairs = {a & b for a in sources for b in targets}
        combinations = {pair & c for pair in pairs for c in services}
        deciding = [0] * len(self.rules)
        for mask in combinations:
            first = mask & -mask
            for index in bits(mask):
                deciding[index] |= first
        return [bits(mask) for mask in deciding]


def expand(policy, source):
    rules = []
    for entry in policy.entries:
        if isinstance(entry, Use):
            rules += expand(source.find("policy", entry.name), source)
        else:
            rules.append(entry)
    return rules


def bits(mask):
    """The numbers of the bits that are 1, in rising order."""
    numbers = []
    while mask:
        lowest = mask & -mask
        numbers.append(lowest.bit_length() - 1)
        mask ^= lowest
    return numbers
