"""The commands that make a report about a chosen policy."""
from engine import decide, takers
from items import ADDRESS, SERVICE, show_set
from language import Match
from model import POLICY, group_of
from reports import Report


def check(model):
    source = model.source
    rules = sum(isinstance(part, Match) for p in source.policies for part in p.body)
    kinds = [d.kind for d in source.definitions]
    return (f"ok: {source.files} files, {kinds.count(ADDRESS)} addresses, "
            f"{kinds.count(SERVICE)} services, {len(source.policies)} policies, {rules} rules")


def show(chosen):
    rows, lines = [], []
    for number, rule in enumerate(chosen.rules, 1):
        source, target, services = map(show_set, (ADDRESS, ADDRESS, SERVICE), rule.box)
        rows.append((number, rule.action, " ".join(source), " ".join(target),
                     " ".join(services), rule.log, rule.place))
        log = " log" if rule.log else ""
        lines.append(f"{number}. {rule.action} {' '.join(source)} -> {' '.join(target)}"
                     f" : {' '.join(services)}{log} [{rule.place}]")
    return Report(("number", "action", "from", "to", "services", "log", "place"),
                  rows, lines, f"default {chosen.default}")


def test(chosen, packets):
    rows, lines = [], []
    allowed = logged = 0
    for packet in packets:
        decision = decide(chosen, packet)
        source, target, service = packet.texts
        allowed += decision.action == "allow"
        logged += decision.log
        rows.append((packet.line, decision.action, *packet.texts, decision.place,
                     decision.log))
        lines.append(f"{packet.line}: {decision.action} {source} -> {target}"
                     f" : {service} by {decision.place}{' log' if decision.log else ''}")
    return Report(("line", "action", "source", "target", "service", "by", "log"), rows, lines,
                  f"{len(packets)} packets, {allowed} allowed, "
                  f"{len(packets) - allowed} denied, {logged} logged")


def audit(model, chosen, name):
    rows, lines = [], []
    for index, rule in enumerate(chosen.rules):
        earlier, left = takers(rule.box, chosen.rules[:index])
        if left:
            continue
        same = all(chosen.rules[i].action == rule.action for i in earlier)
        kind = "redundant" if same else "shadowed"
        by = [i + 1 for i in earlier]
        rows.append((kind, index + 1, rule.place, by, "", ""))
        lines.append(f"{index + 1}. {rule.place} {kind} by {', '.join(map(str, by))}")
    used = model.used_by([(POLICY, name)])
    for line in model.owners:
        group = group_of(line)
        if (group, line.name) not in used:
            rows.append(("unused", 0, line.place, [], group, line.name))
            lines.append(f"{line.place} unused {group} {line.name}")
    return Report(("kind", "number", "place", "by", "group", "name"), rows, lines,
                  f"{len(chosen.rules)} rules, {len(rows)} findings", 3 if rows else 0)
