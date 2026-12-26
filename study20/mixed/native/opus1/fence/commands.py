"""The four commands. Each returns its report."""
from audit import Finding, idle_rules, unused_names
from items import address_set_text, address_text, service_set_text, service_text
from names import Names
from packets import deciding_rule, read_packets
from report import Report, flag_field, list_field, number_field, string_field


class Outcome:
    def __init__(self, text: str, status: int) -> None:
        self.text = text
        self.status = status


def check(names: Names) -> Outcome:
    contents = names.contents
    rules = 0
    for policy in contents.policies:
        for line in policy.lines:
            if line.used_policy == "":
                rules += 1
    text = ("ok: " + str(len(contents.paths)) + " files, " + str(len(contents.addresses))
            + " addresses, " + str(len(contents.services)) + " services, "
            + str(len(contents.policies)) + " policies, " + str(rules) + " rules\n")
    return Outcome(text, 0)


def show(names: Names, policy: str, style: str) -> Outcome:
    report = Report(style, ["number", "action", "from", "to", "services", "log", "place"])
    for index, rule in enumerate(names.rules_of(policy)):
        number = index + 1
        sources = address_set_text(rule.sources)
        targets = address_set_text(rule.targets)
        services = service_set_text(rule.services)
        place = rule.place.text()
        text = (str(number) + ". " + rule.action + " " + sources + " -> " + targets + " : "
                + services + (" log" if rule.log else "") + " [" + place + "]")
        report.add(text, [number_field(number), string_field(rule.action),
                          string_field(sources), string_field(targets), string_field(services),
                          flag_field(rule.log), string_field(place)])
    return Outcome(report.finish("default " + names.policies[policy].default), 0)


def test(names: Names, policy: str, style: str, packets_path: str) -> Outcome:
    packets = read_packets(packets_path)
    rules = names.rules_of(policy)
    report = Report(style, ["line", "action", "source", "target", "service", "by", "log"])
    allowed = 0
    logged = 0
    for packet in packets:
        action = names.policies[policy].default
        place = "default"
        log = False
        index = deciding_rule(rules, packet)
        if index >= 0:
            action = rules[index].action
            place = rules[index].place.text()
            log = rules[index].log
        if action == "allow":
            allowed += 1
        if log:
            logged += 1
        source = address_text(packet.source)
        target = address_text(packet.target)
        service = service_text(packet.service)
        text = (str(packet.line) + ": " + action + " " + source + " -> " + target + " : "
                + service + " by " + place + (" log" if log else ""))
        report.add(text, [number_field(packet.line), string_field(action),
                          string_field(source), string_field(target), string_field(service),
                          string_field(place), flag_field(log)])
    last = (str(len(packets)) + " packets, " + str(allowed) + " allowed, "
            + str(len(packets) - allowed) + " denied, " + str(logged) + " logged")
    return Outcome(report.finish(last), 0)


def finding_text(finding: Finding) -> str:
    place = finding.place.text()
    if finding.number == 0:
        return place + " " + finding.kind + " " + finding.group + " " + finding.name
    return (str(finding.number) + ". " + place + " " + finding.kind + " by "
            + ", ".join([str(number) for number in finding.by]))


def audit(names: Names, policy: str, style: str) -> Outcome:
    rules = names.rules_of(policy)
    findings = idle_rules(rules) + unused_names(names, policy)
    report = Report(style, ["kind", "number", "place", "by", "group", "name"])
    for finding in findings:
        report.add(finding_text(finding),
                   [string_field(finding.kind), number_field(finding.number),
                    string_field(finding.place.text()), list_field(finding.by),
                    string_field(finding.group), string_field(finding.name)])
    text = report.finish(str(len(rules)) + " rules, " + str(len(findings)) + " findings")
    return Outcome(text, 3 if len(findings) > 0 else 0)
