"""The `test` command."""
import formats
import items
import sets

KEYS = ("line", "action", "source", "target", "service", "by", "log")


def report(model, policy, fmt, packets):
    rules = model.rules_of(policy)
    records, lines = [], []
    allowed = logged = 0
    for number, source, target, service in packets:
        packet = (source, target, service)
        action, place, log = policy.default, "default", False
        for rule in rules:
            if all(map(sets.contains, model.rule_sets[rule], packet)):
                action, place, log = rule.action, rule.place, rule.log
                break
        record = dict(zip(KEYS, (
            number, action, items.format_address(source),
            items.format_address(target),
            items.format_services(((service, service),)), place, log)))
        records.append(record)
        lines.append("%d: %s %s -> %s : %s by %s%s" % (
            number, action, record["source"], record["target"],
            record["service"], place, " log" if log else ""))
        allowed += action == "allow"
        logged += log
    lines.append("%d packets, %d allowed, %d denied, %d logged"
                 % (len(packets), allowed, len(packets) - allowed, logged))
    return formats.render(fmt, KEYS, records, lines)
