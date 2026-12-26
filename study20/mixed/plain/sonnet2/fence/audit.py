"""The `audit` command: rules and definitions without effect."""
import boxes
import formats

KEYS = ("kind", "number", "place", "by", "group", "name")


def dead_rules(model, rules):
    """(number, rule, numbers of the rules deciding it) for each dead rule."""
    for number, rule in enumerate(rules, 1):
        remaining = [model.rule_sets[rule]]   # what no earlier rule decides
        deciders = []
        for earlier, other in enumerate(rules[:number - 1], 1):
            box = model.rule_sets[other]
            if not any(boxes.overlaps(piece, box) for piece in remaining):
                continue
            deciders.append(earlier)
            remaining = [left for piece in remaining
                         for left in boxes.subtract(piece, box)]
            if not remaining:
                yield number, rule, deciders
                break


def report(model, policy, fmt):
    """Return (report, number of findings)."""
    rules = model.rules_of(policy)
    records, lines = [], []
    for number, rule, deciders in dead_rules(model, rules):
        same = all(rules[n - 1].action == rule.action for n in deciders)
        kind = "redundant" if same else "shadowed"
        records.append(dict(zip(KEYS, (kind, number, rule.place, deciders,
                                       "", ""))))
        lines.append("%d. %s %s by %s" % (number, rule.place, kind,
                                          ", ".join(map(str, deciders))))
    used = model.used_by(policy)
    for item in sorted(model.source.definitions, key=lambda d: d.order):
        if item not in used:
            records.append(dict(zip(KEYS, ("unused", 0, item.place, [],
                                           item.group, item.name))))
            lines.append("%s unused %s %s" % (item.place, item.group,
                                              item.name))
    findings = len(lines)
    lines.append("%d rules, %d findings" % (len(rules), findings))
    return formats.render(fmt, KEYS, records, lines), findings
