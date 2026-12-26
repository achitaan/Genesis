"""Finds rules that decide no packet and definitions that are not used."""

from dataclasses import dataclass


@dataclass
class DeadRule:
    flat_rule: object
    kind: str       # redundant or shadowed
    by: list        # numbers of the rules that decide its packets


def dead_rules(rules):
    """The rules of a list of FlatRules that decide no packet at all."""
    boxes = list(zip(as_bits([rule.sources for rule in rules]),
                     as_bits([rule.targets for rule in rules]),
                     as_bits([rule.services for rule in rules])))
    found = []
    for index, rule in enumerate(rules):
        by = deciding(boxes, index)
        if by is not None:
            same = all(rules[other].action == rule.action for other in by)
            found.append(DeadRule(rule, "redundant" if same else "shadowed",
                                  [rules[other].number for other in by]))
    return found


def as_bits(sets):
    """Turn sets of ranges into numbers whose bits stand for pieces of the whole.

    The whole is cut at every border of a range. Pieces that are in the same sets share a bit,
    so that every set is a union of whole bits.
    """
    changes = {}  # border -> sets that begin or end there
    for index, ranges in enumerate(sets):
        for first, last in ranges:
            changes[first] = changes.get(first, 0) ^ (1 << index)
            changes[last + 1] = changes.get(last + 1, 0) ^ (1 << index)
    members = set()
    current = 0
    for border in sorted(changes):
        current ^= changes[border]
        members.add(current)
    members.discard(0)
    result = [0] * len(sets)
    for bit, member in enumerate(sorted(members)):
        while member:
            lowest = member & -member
            result[lowest.bit_length() - 1] |= 1 << bit
            member ^= lowest
    return result


def deciding(boxes, index):
    """The rules that decide the packets of a rule, or None if it decides one itself.

    A box is a set of packets: all combinations of its sources, targets and services.
    """
    by = []
    remaining = [boxes[index]]  # boxes without common packets, not decided so far
    for other in range(index):
        sources, targets, services = boxes[other]
        rest = []
        hit = False
        for box in remaining:
            common_sources = box[0] & sources
            common_targets = box[1] & targets
            common_services = box[2] & services
            if not (common_sources and common_targets and common_services):
                rest.append(box)
                continue
            hit = True
            if box[0] != common_sources:
                rest.append((box[0] & ~sources, box[1], box[2]))
            if box[1] != common_targets:
                rest.append((common_sources, box[1] & ~targets, box[2]))
            if box[2] != common_services:
                rest.append((common_sources, common_targets, box[2] & ~services))
        if hit:
            by.append(other)
        remaining = rest
        if not remaining:
            return by
    return None


def unused(policy_set, policy):
    """The definitions that a policy does not use, in the order of errors."""
    used = policy_set.used_by(policy)
    return sorted((definition for definition in policy_set.definitions
                   if (definition.group, definition.name) not in used),
                  key=lambda definition: definition.line.order)
