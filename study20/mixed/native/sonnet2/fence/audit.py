"""Rules and definitions that never have any effect."""
import sets
from analysis import reachable


class Finding:
    def __init__(self, kind, number, place, by, group, name):
        self.kind = kind  # "redundant", "shadowed" or "unused"
        self.number = number
        self.place = place
        self.by = by
        self.group = group
        self.name = name


class Box:
    """All packets with a source, a target and a service from three sets."""

    def __init__(self, sources, targets, services):
        self.sources = sources
        self.targets = targets
        self.services = services


def overlaps(box, rule):
    return (len(sets.intersect(box.sources, rule.sources)) > 0
            and len(sets.intersect(box.targets, rule.targets)) > 0
            and len(sets.intersect(box.services, rule.services)) > 0)


def cut(box, rule, rest):
    """Adds to rest what the box has outside the rule."""
    outside = sets.subtract(box.sources, rule.sources)
    if len(outside) > 0:
        rest.append(Box(outside, box.targets, box.services))
    sources = sets.intersect(box.sources, rule.sources)
    outside = sets.subtract(box.targets, rule.targets)
    if len(outside) > 0:
        rest.append(Box(sources, outside, box.services))
    targets = sets.intersect(box.targets, rule.targets)
    outside = sets.subtract(box.services, rule.services)
    if len(outside) > 0:
        rest.append(Box(sources, targets, outside))


def dead_rules(rules):
    findings = []
    for i in range(len(rules)):
        rule = rules[i]
        remaining = [Box(rule.sources, rule.targets, rule.services)]
        by = []
        for j in range(i):
            earlier = rules[j]
            rest = []
            hit = False
            for box in remaining:
                if overlaps(box, earlier):
                    hit = True
                    cut(box, earlier, rest)
                else:
                    rest.append(box)
            remaining = rest
            if hit:
                by.append(j + 1)
            if len(remaining) == 0:
                break
        if len(remaining) == 0:
            kind = "redundant"
            for number in by:
                if rules[number - 1].line.action != rule.line.action:
                    kind = "shadowed"
            findings.append(Finding(kind, i + 1, rule.line.place, by, "", ""))
    return findings


def unused_names(program, policy):
    used = reachable(program, [("policy", policy)])
    # The names in the rules of the used policies, and what those use.
    start = []
    for group, name in used:
        for line in program.defined(group)[name].body:
            for kind, items in line.item_lists():
                for item in items:
                    word = item[1:] if item.startswith("!") else item
                    if word in program.defined(kind):
                        start.append((kind, word))
    used = used | reachable(program, start)
    unused = []
    for line in program.lines:
        if line.kind == "address" or line.kind == "service" or line.kind == "policy":
            if (line.kind, line.name) not in used:
                unused.append(line)
    unused.sort(key=lambda line: (line.file_number, line.number))
    return [Finding("unused", 0, line.place, [], line.kind, line.name) for line in unused]


def audit(program, policy, rules):
    return dead_rules(rules) + unused_names(program, policy)
