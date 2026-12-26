"""The reports of show, test and audit in their three formats."""
from items import address_text, addresses_text, services_text

KEYS = {
    "show": ("number", "action", "from", "to", "services", "log", "place"),
    "test": ("line", "action", "source", "target", "service", "by", "log"),
    "audit": ("kind", "number", "place", "by", "group", "name"),
}


def quoted(value):
    return '"' + value + '"'


def flag(value, style):
    if style == "csv":
        return "yes" if value else "no"
    return "true" if value else "false"


def table(command, style, rows):
    """rows holds lists of values that are already written for the style."""
    keys = KEYS[command]
    lines = []
    if style == "csv":
        lines.append(",".join(keys))
        for row in rows:
            lines.append(",".join(row))
    else:
        for row in rows:
            fields = []
            for i in range(len(keys)):
                fields.append(quoted(keys[i]) + ":" + row[i])
            lines.append("{" + ",".join(fields) + "}")
    return lines


def text_value(value, style):
    if style == "json":
        return quoted(value)
    return value


def show_report(rules, default, style):
    lines = []
    rows = []
    for i in range(len(rules)):
        rule = rules[i]
        line = rule.line
        sources = addresses_text(rule.sources)
        targets = addresses_text(rule.targets)
        services = services_text(rule.services)
        log = " log" if line.log else ""
        lines.append("%d. %s %s -> %s : %s%s [%s]"
                     % (i + 1, line.action, sources, targets, services, log, line.place))
        rows.append([str(i + 1), text_value(line.action, style), text_value(sources, style),
                     text_value(targets, style), text_value(services, style),
                     flag(line.log, style), text_value(line.place, style)])
    lines.append("default " + default)
    if style == "text":
        return lines
    return table("show", style, rows)


class Verdict:
    def __init__(self, number, action, source, target, service, by, log):
        self.number = number
        self.action = action
        self.source = source
        self.target = target
        self.service = service  # as written
        self.by = by
        self.log = log


def test_report(verdicts, style):
    lines = []
    rows = []
    allowed = 0
    logged = 0
    for verdict in verdicts:
        source = address_text(verdict.source)
        target = address_text(verdict.target)
        log = " log" if verdict.log else ""
        lines.append("%d: %s %s -> %s : %s by %s%s"
                     % (verdict.number, verdict.action, source, target, verdict.service,
                        verdict.by, log))
        rows.append([str(verdict.number), text_value(verdict.action, style),
                     text_value(source, style), text_value(target, style),
                     text_value(verdict.service, style), text_value(verdict.by, style),
                     flag(verdict.log, style)])
        if verdict.action == "allow":
            allowed += 1
        if verdict.log:
            logged += 1
    lines.append("%d packets, %d allowed, %d denied, %d logged"
                 % (len(verdicts), allowed, len(verdicts) - allowed, logged))
    if style == "text":
        return lines
    return table("test", style, rows)


def audit_report(findings, rule_count, style):
    lines = []
    rows = []
    for finding in findings:
        numbers = [str(number) for number in finding.by]
        if finding.kind == "unused":
            lines.append(finding.place + " unused " + finding.group + " " + finding.name)
        else:
            lines.append("%d. %s %s by %s"
                         % (finding.number, finding.place, finding.kind, ", ".join(numbers)))
        by = " ".join(numbers)
        if style == "json":
            by = "[" + ",".join(numbers) + "]"
        rows.append([text_value(finding.kind, style), str(finding.number),
                     text_value(finding.place, style), by,
                     text_value(finding.group, style), text_value(finding.name, style)])
    lines.append("%d rules, %d findings" % (rule_count, len(findings)))
    if style == "text":
        return lines
    return table("audit", style, rows)
