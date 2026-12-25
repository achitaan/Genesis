"""The rules of the check command."""
from collections import defaultdict

from lookup import find
from model import TYPES, name_key

RULES = ["unreadable", "soa", "no-ns", "cname-mix", "target-cname", "dangling", "ttl-mix"]
WARNINGS = ("ttl-mix",)


class Finding:
    def __init__(self, zone, rule, owner, detail=""):
        self.zone = zone
        self.rule = rule
        self.owner = owner
        self.detail = detail

    @property
    def is_error(self):
        return self.rule not in WARNINGS

    def sort_key(self):
        return self.zone, name_key(self.owner), RULES.index(self.rule), self.detail

    def __str__(self):
        text = "%s: %s: %s %s %s" % (self.zone, "error" if self.is_error else "warning",
                                     self.rule, self.owner, self.detail)
        return text.rstrip()


def target_findings(zones, zone, record):
    state, records = find(zones, record.target)
    if state in ("outside", "referral"):
        return
    types = {other.type for other in records}
    if record.type != "CNAME" and "CNAME" in types:
        yield Finding(zone.name, "target-cname", record.owner, record.target)
    elif not types or (record.type != "CNAME" and "A" not in types):
        yield Finding(zone.name, "dangling", record.owner, record.target)


def zone_findings(zones, zone):
    if zone.soa() is None:
        yield Finding(zone.name, "soa", zone.apex)
    if not zone.of(zone.apex, "NS"):
        yield Finding(zone.name, "no-ns", zone.apex)
    owners = defaultdict(list)
    for record in zone.records.values():
        owners[record.owner].append(record)
        if record.type in ("NS", "MX", "CNAME"):
            yield from target_findings(zones, zone, record)
    for owner, records in owners.items():
        if len(records) > 1 and any(record.type == "CNAME" for record in records):
            yield Finding(zone.name, "cname-mix", owner)
        for type_ in TYPES:
            if len({record.ttl for record in records if record.type == type_}) > 1:
                yield Finding(zone.name, "ttl-mix", owner, type_)


def check(zones, unreadable=None):
    """All findings in order, each once. `unreadable` maps zone names to line numbers."""
    findings = {}
    for name, line in (unreadable or {}).items():
        findings[name] = Finding(name, "unreadable", "line", str(line))
    for zone in zones.values():
        for finding in zone_findings(zones, zone):
            findings[str(finding)] = finding
    return sorted(findings.values(), key=Finding.sort_key)
