"""The reports of show, test and audit in the formats text, csv and json."""
from checks import Checker
from model import ADDRESS, POLICY, SERVICE, Place, Policy
from packets import Packet
from ranges import format_addresses, format_services
from rules import Rule, rules_before


def quote(text: str) -> str:
    return '"' + text + '"'


class Row:
    """One line of a report in all formats; json has the values as they are written there."""

    def __init__(self, text: str, csv: list[str], json: list[str]) -> None:
        self.text = text
        self.csv = csv
        self.json = json


class Report:
    def __init__(self, headings: list[str]) -> None:
        self.headings = headings
        self.rows: list[Row] = []
        self.last = ""  # only for text

    def lines(self, form: str) -> list[str]:
        if form == "csv":
            return [",".join(self.headings)] + [",".join(row.csv) for row in self.rows]
        if form == "json":
            return [self.json_line(row) for row in self.rows]
        return [row.text for row in self.rows] + [self.last]

    def json_line(self, row: Row) -> str:
        pairs: list[str] = []
        for i in range(len(self.headings)):
            pairs.append(quote(self.headings[i]) + ":" + row.json[i])
        return "{" + ",".join(pairs) + "}"


def show_report(policy: Policy, rules: list[Rule]) -> Report:
    report = Report(["number", "action", "from", "to", "services", "log", "place"])
    for rule in rules:
        number = str(rule.number)
        sources = format_addresses(rule.block.sources)
        targets = format_addresses(rule.block.targets)
        services = format_services(rule.block.services)
        place = rule.place.text()
        text = f"{number}. {rule.action} {sources} -> {targets} : {services}"
        if rule.log:
            text += " log"
        report.rows.append(Row(
            f"{text} [{place}]",
            [number, rule.action, sources, targets, services, "yes" if rule.log else "no", place],
            [number, quote(rule.action), quote(sources), quote(targets), quote(services),
             "true" if rule.log else "false", quote(place)]))
    report.last = "default " + policy.default
    return report


def test_report(policy: Policy, rules: list[Rule], packets: list[Packet]) -> Report:
    report = Report(["line", "action", "source", "target", "service", "by", "log"])
    allowed = 0
    logged = 0
    for packet in packets:
        action = policy.default
        by = "default"
        log = False
        for rule in rules:
            if rule.block.contains(packet.source, packet.target, packet.service):
                action = rule.action
                by = rule.place.text()
                log = rule.log
                break
        if action == "allow":
            allowed += 1
        if log:
            logged += 1
        line = str(packet.line)
        source = packet.source_text
        target = packet.target_text
        service = packet.service_text
        text = f"{line}: {action} {source} -> {target} : {service} by {by}"
        if log:
            text += " log"
        report.rows.append(Row(
            text,
            [line, action, source, target, service, by, "yes" if log else "no"],
            [line, quote(action), quote(source), quote(target), quote(service), quote(by),
             "true" if log else "false"]))
    total = len(packets)
    report.last = f"{total} packets, {allowed} allowed, {total - allowed} denied, {logged} logged"
    return report


def covered_row(rule: Rule, deciding: list[Rule]) -> Row:
    """The finding for a rule that decides nothing."""
    kind = "redundant"
    numbers: list[str] = []
    for other in deciding:
        numbers.append(str(other.number))
        if other.action != rule.action:
            kind = "shadowed"
    number = str(rule.number)
    place = rule.place.text()
    return Row(f"{number}. {place} {kind} by " + ", ".join(numbers),
               [kind, number, place, " ".join(numbers), "", ""],
               [quote(kind), number, quote(place), "[" + ",".join(numbers) + "]", '""', '""'])


def unused_row(place: Place, group: str, name: str) -> Row:
    where = place.text()
    return Row(f"{where} unused {group} {name}",
               ["unused", "0", where, "", group, name],
               [quote("unused"), "0", quote(where), "[]", quote(group), quote(name)])


def audit_report(checker: Checker, policy: Policy, rules: list[Rule]) -> Report:
    report = Report(["kind", "number", "place", "by", "group", "name"])
    for rule in rules:
        deciding = rules_before(rules, rule)
        if len(deciding) > 0:
            report.rows.append(covered_row(rule, deciding))
    used = checker.used_names(policy.name)
    unused: list[tuple[Place, str, str]] = []
    for address in checker.addresses.definitions:
        if address.name not in used[ADDRESS]:
            unused.append((address.place, ADDRESS, address.name))
    for service in checker.services.definitions:
        if service.name not in used[SERVICE]:
            unused.append((service.place, SERVICE, service.name))
    for other in checker.policy_set.policies:
        if other.name not in used[POLICY]:
            unused.append((other.place, POLICY, other.name))
    unused.sort(key=lambda entry: (entry[0].file_number, entry[0].line))
    for place, group, name in unused:
        report.rows.append(unused_row(place, group, name))
    report.last = f"{len(rules)} rules, {len(report.rows)} findings"
    return report
