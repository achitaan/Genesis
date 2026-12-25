"""Rules that never decide and definitions that are never used.

A box is a (sources, targets, services) triple of sets: all packets with a
source, target and service out of these.
"""

import sets


def overlaps(box, other):
    return all(sets.intersection(a, b) for a, b in zip(box, other))


def subtract(box, other):
    """Boxes that together hold what is in box and not in other."""
    pieces = []
    rest = list(box)
    for side in range(3):
        outside = sets.difference(rest[side], other[side])
        if outside:
            pieces.append(tuple(rest[:side] + [outside] + rest[side + 1:]))
        rest[side] = sets.intersection(rest[side], other[side])
    return pieces


def join(boxes):
    """Unite boxes that differ in one side only, to keep the list short."""
    for side in range(3):
        groups = {}
        for box in boxes:
            key = box[:side] + box[side + 1:]
            groups.setdefault(key, []).append(box[side])
        boxes = [key[:side] + (sets.union(values),) + key[side:]
                 for key, values in groups.items()]
    return boxes


def deciders(rules, index):
    """None if rule index decides some packet, else the numbers of the
    earlier rules that decide its packets."""
    remaining = [rules[index].box]
    numbers = []
    for number, earlier in enumerate(rules[:index], 1):
        if not any(overlaps(box, earlier.box) for box in remaining):
            continue
        numbers.append(number)
        pieces = []
        for box in remaining:
            if overlaps(box, earlier.box):
                pieces.extend(subtract(box, earlier.box))
            else:
                pieces.append(box)
        if not pieces:
            return numbers
        remaining = join(pieces)
    return None


def dead_rules(rules):
    """(number, rule, kind, numbers) of the rules that decide nothing."""
    for index, rule in enumerate(rules):
        numbers = deciders(rules, index)
        if numbers is None:
            continue
        same = all(rules[n - 1].action == rule.action for n in numbers)
        yield index + 1, rule, "redundant" if same else "shadowed", numbers


def unused_definitions(configuration, policy_name):
    used = configuration.used_by(policy_name)
    return [s for s in configuration.definition_lines()
            if (s.kind, s.name) not in used]
