"""The `show` command."""
import formats
import items

KEYS = ("number", "action", "from", "to", "services", "log", "place")


def report(model, policy, fmt):
    records, lines = [], []
    for number, rule in enumerate(model.rules_of(policy), 1):
        source, target, services = model.rule_sets[rule]
        record = dict(zip(KEYS, (
            number, rule.action, items.format_addresses(source),
            items.format_addresses(target), items.format_services(services),
            rule.log, rule.place)))
        records.append(record)
        lines.append("%d. %s %s -> %s : %s%s [%s]" % (
            number, rule.action, record["from"], record["to"],
            record["services"], " log" if rule.log else "", rule.place))
    lines.append("default " + policy.default)
    return formats.render(fmt, KEYS, records, lines)
