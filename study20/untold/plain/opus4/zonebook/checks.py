"""Finds mistakes in zones."""
from collections import namedtuple

from lookup import find_records
from names import name_order

KINDS = ["soa", "no-ns", "cname-mix", "target-cname", "dangling", "ttl-mix"]  # in order
WARNINGS = {"ttl-mix"}


class Finding(namedtuple("Finding", "zone kind owner detail")):
    """detail is the last field, or None if the owner is the last one."""

    @property
    def is_error(self):
        return self.kind not in WARNINGS

    def __str__(self):
        text = "%s: %s: %s %s" % (self.zone, "error" if self.is_error else "warning",
                                  self.kind, self.owner)
        return text if self.detail is None else text + " " + self.detail


def check_zone(zone, zones):
    """The findings of one zone, in order; zones are all readable ones."""
    found = set()

    def add(kind, owner, detail=None):
        found.add(Finding(zone.name, kind, owner, detail))

    if zone.soa is None:
        add("soa", zone.apex)
    if not zone.records_of(zone.apex, "NS"):
        add("no-ns", zone.apex)
    for owner, records in zone.by_owner.items():
        if len(records) > 1 and any(record.type == "CNAME" for record in records):
            add("cname-mix", owner)
        ttls = {}
        for record in records:
            if ttls.setdefault(record.type, record.ttl) != record.ttl:
                add("ttl-mix", owner, record.type)
    for record in zone.records:
        if record.target:
            for kind in _check_target(record, zones):
                add(kind, record.owner, record.target)
    return sorted(found, key=lambda finding: (
        name_order(finding.owner), KINDS.index(finding.kind), finding.detail or ""))


def _check_target(record, zones):
    """The kinds of findings about the target of an NS, MX or CNAME record."""
    status, records = find_records(zones, record.target)
    if status in ("outside", "referral"):
        return []
    types = {found.type for found in records}
    if not types or record.type != "CNAME" and not types & {"A", "CNAME"}:
        return ["dangling"]
    if record.type != "CNAME" and "CNAME" in types:
        return ["target-cname"]
    return []
