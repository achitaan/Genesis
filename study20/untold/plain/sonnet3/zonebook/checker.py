"""The findings of check."""
import names
import records
from resolver import Resolver

KINDS = ("soa", "no-ns", "cname-mix", "target-cname", "dangling", "ttl-mix")
WARNINGS = ("ttl-mix",)


def soa_is_right(zone, found):
    soas = [r for r in found if r.type == "SOA"]
    return len(soas) == 1 and soas[0].owner == zone + "."


def zone_findings(zone, found, resolver):
    """A set of (owner, kind, last field or None, text of the line)."""
    apex = zone + "."
    result = set()

    def add(kind, owner, *fields):
        level = "warning" if kind in WARNINGS else "error"
        text = "%s: %s: %s %s" % (zone, level, kind, " ".join((owner,) + fields))
        result.add((owner, kind, fields[-1] if fields else "", text))

    if not soa_is_right(zone, found):
        add("soa", apex)
    if not any(r.owner == apex and r.type == "NS" for r in found):
        add("no-ns", apex)
    by_owner = {}
    ttls = {}
    for record in found:
        by_owner.setdefault(record.owner, []).append(record)
        ttls.setdefault((record.owner, record.type), set()).add(record.ttl)
    for owner, own in by_owner.items():
        if len(own) > 1 and any(r.type == "CNAME" for r in own):
            add("cname-mix", owner)
    for (owner, kind), values in ttls.items():
        if len(values) > 1:
            add("ttl-mix", owner, kind)
    for record in found:
        name = records.target(record)
        if name is None:
            continue
        outcome, there = resolver.step(name)
        if outcome in ("outside", "referral"):
            continue
        types = {r.type for r in there}
        address = record.type in ("NS", "MX")
        if address and "CNAME" in types:
            add("target-cname", record.owner, name)
        if outcome == "nxdomain" or not types or (address and not types & {"A", "CNAME"}):
            add("dangling", record.owner, name)
    return result


def check(zones, unreadable, selected):
    """The lines for the selected zones and the numbers of errors and warnings."""
    resolver = Resolver(zones)
    lines = []
    errors = warnings = 0
    for zone in sorted(selected):
        if zone in unreadable:
            lines.append("%s: error: unreadable line %d" % (zone, unreadable[zone]))
            errors += 1
            continue
        findings = zone_findings(zone, zones[zone], resolver)
        for owner, kind, last, text in sorted(
                findings, key=lambda f: (names.order_key(f[0]), KINDS.index(f[1]), f[2])):
            lines.append(text)
            if kind in WARNINGS:
                warnings += 1
            else:
                errors += 1
    return lines, errors, warnings
