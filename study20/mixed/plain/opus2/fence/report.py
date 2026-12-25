"""Reports: what show, test and audit find, and its forms text, csv and json."""

import json
from dataclasses import dataclass, field

import audit
from items import ADDRESS, SERVICE, contains, set_text


@dataclass
class Report:
    keys: list
    last: str = ""                             # last line of the text form
    texts: list = field(default_factory=list)  # the other lines of the text form
    rows: list = field(default_factory=list)   # the values of each of them, by keys

    def add(self, text, *values):
        self.texts.append(text)
        self.rows.append(values)

    def lines(self, form):
        if form == "text":
            return self.texts + [self.last]
        if form == "csv":
            return [",".join(self.keys)] + [",".join(map(csv_text, row)) for row in self.rows]
        return [json.dumps(dict(zip(self.keys, row)), separators=(",", ":"))
                for row in self.rows]


def csv_text(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return " ".join(map(str, value))
    return str(value)


def show(policy, rules):
    report = Report(["number", "action", "from", "to", "services", "log", "place"])
    for rule in rules:
        sources = set_text(ADDRESS, rule.sources)
        targets = set_text(ADDRESS, rule.targets)
        services = set_text(SERVICE, rule.services)
        log = rule.rule.log
        report.add("%d. %s %s -> %s : %s%s [%s]" % (rule.number, rule.action, sources, targets,
                                                   services, " log" * log, rule.place),
                   rule.number, rule.action, sources, targets, services, log, rule.place)
    report.last = "default " + policy.default
    return report


def test(policy, rules, packets):
    report = Report(["line", "action", "source", "target", "service", "by", "log"])
    allowed = logged = 0
    for packet in packets:
        rule = first_match(rules, packet)
        action = rule.action if rule else policy.default
        place = rule.place if rule else "default"
        log = bool(rule and rule.rule.log)
        report.add("%d: %s %s -> %s : %s by %s%s" % (packet.line, action, *packet.texts, place,
                                                    " log" * log),
                   packet.line, action, *packet.texts, place, log)
        allowed += action == "allow"
        logged += log
    report.last = "%d packets, %d allowed, %d denied, %d logged" % (
        len(packets), allowed, len(packets) - allowed, logged)
    return report


def first_match(rules, packet):
    for rule in rules:
        if (contains(rule.sources, packet.source) and contains(rule.targets, packet.target)
                and contains(rule.services, packet.service)):
            return rule
    return None


def audit_report(policy_set, policy, rules):
    report = Report(["kind", "number", "place", "by", "group", "name"])
    for dead in audit.dead_rules(rules):
        rule = dead.flat_rule
        report.add("%d. %s %s by %s" % (rule.number, rule.place, dead.kind,
                                        ", ".join(map(str, dead.by))),
                   dead.kind, rule.number, rule.place, dead.by, "", "")
    for definition in audit.unused(policy_set, policy):
        place = definition.line.place
        report.add("%s unused %s %s" % (place, definition.group, definition.name),
                   "unused", 0, place, [], definition.group, definition.name)
    report.last = "%d rules, %d findings" % (len(rules), len(report.rows))
    return report
