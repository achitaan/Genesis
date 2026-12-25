"""The reports of the commands show, test and audit."""
import json

from items import address_text, addresses_text, services_text
from model import reachable


class Report:
    """Records, which are the same in all formats, and what only the text
    has: a way to write a record as a line, and a last line."""

    def __init__(self, keys, records, record_text, last_line):
        self.keys = keys
        self.records = records        # tuples of values in the order of keys
        self.record_text = record_text
        self.last_line = last_line

    def lines(self, layout):
        if layout == "csv":
            return [",".join(self.keys),
                    *(",".join(map(csv_value, r)) for r in self.records)]
        if layout == "json":
            return [json.dumps(dict(zip(self.keys, record)),
                               separators=(",", ":"), ensure_ascii=False)
                    for record in self.records]
        return [*(self.record_text(*r) for r in self.records), self.last_line]


def csv_value(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return " ".join(map(str, value))
    return str(value)


def show(rule_set):
    records = []
    for number, rule in enumerate(rule_set.rules, 1):
        sources, targets, services = rule.sets
        records.append((number, rule.action, addresses_text(sources),
                        addresses_text(targets), services_text(services),
                        rule.log, str(rule.place)))
    return Report(
        ("number", "action", "from", "to", "services", "log", "place"),
        records, show_text, f"default {rule_set.policy.default}")


def show_text(number, action, sources, targets, services, log, place):
    return (f"{number}. {action} {sources} -> {targets} : {services}"
            f"{' log' if log else ''} [{place}]")


def test(rule_set, packets):
    records = []
    for packet in packets:
        rule = rule_set.decide(packet.source, packet.target, packet.service)
        records.append((
            packet.line, rule.action if rule else rule_set.policy.default,
            address_text(packet.source), address_text(packet.target),
            services_text([(packet.service, packet.service)]),
            str(rule.place) if rule else "default",
            rule.log if rule else False))
    allowed = sum(record[1] == "allow" for record in records)
    logged = sum(record[-1] for record in records)
    return Report(
        ("line", "action", "source", "target", "service", "by", "log"),
        records, test_text,
        f"{len(records)} packets, {allowed} allowed,"
        f" {len(records) - allowed} denied, {logged} logged")


def test_text(line, action, source, target, service, by, log):
    return (f"{line}: {action} {source} -> {target} : {service} by {by}"
            f"{' log' if log else ''}")


def audit(rule_set, source):
    rules = rule_set.rules
    records = []
    for index, deciders in enumerate(rule_set.deciders()):
        if index not in deciders:
            rule = rules[index]
            same = all(rules[i].action == rule.action for i in deciders)
            records.append(("redundant" if same else "shadowed", index + 1,
                            str(rule.place), [i + 1 for i in deciders],
                            "", ""))
    policy = rule_set.policy
    used = reachable(policy, source) | {(policy.group, policy.name)}
    for item in sorted(source.named, key=lambda item: item.place):
        if (item.group, item.name) not in used:
            records.append(("unused", 0, str(item.place), [], item.group,
                            item.name))
    return Report(("kind", "number", "place", "by", "group", "name"),
                  records, audit_text,
                  f"{len(rules)} rules, {len(records)} findings")


def audit_text(kind, number, place, by, group, name):
    if kind == "unused":
        return f"{place} unused {group} {name}"
    return f"{number}. {place} {kind} by {', '.join(map(str, by))}"
