"""The reports of show, test and audit.

A report is a list of entries, one per line, and a last line that only the
text format has. An entry is (text line, list of (key, value)).
"""

import json

import audit
from items import format_addresses, format_services

KEYS = {
    "show": "number,action,from,to,services,log,place",
    "test": "line,action,source,target,service,by,log",
    "audit": "kind,number,place,by,group,name",
}


class Report:
    def __init__(self, command, entries, last_line, findings=0):
        self.command = command
        self.entries = entries
        self.last_line = last_line
        self.findings = findings

    def render(self, style):
        if style == "text":
            lines = [text for text, _ in self.entries] + [self.last_line]
        elif style == "csv":
            lines = [KEYS[self.command]]
            lines += [",".join(csv_value(v) for _, v in values)
                      for _, values in self.entries]
        else:
            lines = [json.dumps(dict(values), separators=(",", ":"))
                     for _, values in self.entries]
        return "".join(line + "\n" for line in lines)


def csv_value(value):
    if value is True or value is False:
        return "yes" if value else "no"
    if isinstance(value, list):
        return " ".join(map(str, value))
    return str(value)


def entry(command, text, *values):
    return text, list(zip(KEYS[command].split(","), values))


def show(rules, default):
    entries = []
    for number, rule in enumerate(rules, 1):
        source = format_addresses(rule.box[0])
        target = format_addresses(rule.box[1])
        services = format_services(rule.box[2])
        text = "%d. %s %s -> %s : %s%s [%s]" % (
            number, rule.action, source, target, services,
            " log" if rule.log else "", rule.where)
        entries.append(entry("show", text, number, rule.action, source,
                             target, services, rule.log, rule.where))
    return Report("show", entries, "default " + default)


def test(rules, default, packets):
    entries = []
    allowed = logged = 0
    for packet in packets:
        rule = next((r for r in rules if packet.matches(r.box)), None)
        action = rule.action if rule else default
        by = rule.where if rule else "default"
        log = bool(rule and rule.log)
        allowed += action == "allow"
        logged += log
        source, target, service = packet.words
        text = "%d: %s %s -> %s : %s by %s%s" % (
            packet.line, action, source, target, service, by,
            " log" if log else "")
        entries.append(entry("test", text, packet.line, action, source,
                             target, service, by, log))
    last = "%d packets, %d allowed, %d denied, %d logged" % (
        len(packets), allowed, len(packets) - allowed, logged)
    return Report("test", entries, last)


def findings(configuration, policy_name):
    rules = configuration.rules_of(policy_name)
    entries = []
    for number, rule, kind, numbers in audit.dead_rules(rules):
        text = "%d. %s %s by %s" % (number, rule.where, kind,
                                    ", ".join(map(str, numbers)))
        entries.append(entry("audit", text, kind, number, rule.where,
                             numbers, "", ""))
    for unused in audit.unused_definitions(configuration, policy_name):
        text = "%s unused %s %s" % (unused.where, unused.kind, unused.name)
        entries.append(entry("audit", text, "unused", 0, unused.where,
                             [], unused.kind, unused.name))
    last = "%d rules, %d findings" % (len(rules), len(entries))
    return Report("audit", entries, last, len(entries))
