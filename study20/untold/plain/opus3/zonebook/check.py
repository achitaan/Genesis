"""Findings: what is wrong or doubtful in the zones."""

from typing import NamedTuple

from lookup import NO_NAME, OK, find_records
from records import owner_key

ERROR = "error"
WARNING = "warning"

# kind -> severity, in the order in which the findings for one owner are listed
KINDS = {
    "soa": ERROR,
    "no-ns": ERROR,
    "cname-mix": ERROR,
    "target-cname": ERROR,
    "dangling": ERROR,
    "ttl-mix": WARNING,
}


class Finding(NamedTuple):
    zone: str
    severity: str
    text: str

    def __str__(self):
        return f"{self.zone}: {self.severity}: {self.text}"


def unreadable_finding(zone_name, line):
    return Finding(zone_name, ERROR, f"unreadable line {line}")


def check_zone(zones, zone):
    """The findings of one of the zones, in order."""
    found = set()       # (kind, owner, last field or nothing)
    if zone.soa() is None:
        found.add(("soa", zone.apex, ""))
    if not zone.owned_by(zone.apex, "NS"):
        found.add(("no-ns", zone.apex, ""))
    by_owner = {}
    for record in zone.records():
        by_owner.setdefault(record.owner, []).append(record)
        if record.target:
            for kind in _target_kinds(zones, record):
                found.add((kind, record.owner, record.target))
    for owner, records in by_owner.items():
        if len(records) > 1 and any(record.type == "CNAME" for record in records):
            found.add(("cname-mix", owner, ""))
        ttls = {}
        for record in records:
            ttls.setdefault(record.type, set()).add(record.ttl)
        found.update(("ttl-mix", owner, type_) for type_, values in ttls.items()
                     if len(values) > 1)

    kinds = list(KINDS)
    ordered = sorted(found, key=lambda item: (owner_key(item[1]), kinds.index(item[0]), item[2]))
    return [Finding(zone.name, KINDS[kind], " ".join(filter(None, (kind, owner, last))))
            for kind, owner, last in ordered]


def _target_kinds(zones, record):
    """The kinds of findings for the target of an NS, MX or CNAME record."""
    result, records = find_records(zones, record.target)
    if result == NO_NAME:
        return ["dangling"]
    if result != OK:
        return []
    types = {found.type for found in records}
    if record.type == "CNAME":
        return [] if types else ["dangling"]
    if "CNAME" in types:
        return ["target-cname"]
    return [] if "A" in types else ["dangling"]
