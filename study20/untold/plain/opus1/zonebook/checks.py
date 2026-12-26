"""Findings about zones."""

from collections import namedtuple

import names
from lookup import FOUND, NXDOMAIN, find_place

# In the order in which they are listed for one owner.
KINDS = ["unreadable", "soa", "no-ns", "cname-mix", "target-cname", "dangling", "ttl-mix"]
WARNINGS = ("ttl-mix",)


class Finding(namedtuple("Finding", "zone kind owner detail")):
    """owner and detail (the last field) may be empty."""

    __slots__ = ()

    @property
    def is_error(self):
        return self.kind not in WARNINGS

    def __str__(self):
        words = [self.zone + ":", "error:" if self.is_error else "warning:", self.kind,
                 self.owner, self.detail]
        return " ".join(word for word in words if word)

    def sort_key(self):
        return names.sort_key(self.owner), KINDS.index(self.kind), self.detail


def unreadable_finding(name, line):
    return Finding(name, "unreadable", "", "line %d" % line)


def check_zone(zone, zones):
    """The findings of a zone, in order, each once."""
    found = set()
    if zone.soa() is None:
        found.add(Finding(zone.name, "soa", zone.apex, ""))
    if not zone.owned(zone.apex, "NS"):
        found.add(Finding(zone.name, "no-ns", zone.apex, ""))
    for owner, records in zone.by_owner.items():
        types = [record.type for record in records]
        if "CNAME" in types and len(records) > 1:
            found.add(Finding(zone.name, "cname-mix", owner, ""))
        for record_type in set(types):
            if len({r.ttl for r in records if r.type == record_type}) > 1:
                found.add(Finding(zone.name, "ttl-mix", owner, record_type))
        for record in records:
            if record.target:
                for kind in _target_problems(record, zones):
                    found.add(Finding(zone.name, kind, owner, record.target))
    return sorted(found, key=Finding.sort_key)


def _target_problems(record, zones):
    place = find_place(zones, record.target)
    types = {r.type for r in place.records}
    if place.state == NXDOMAIN:
        yield "dangling"
    elif place.state == FOUND:
        for_host = record.type in ("NS", "MX")
        if for_host and "CNAME" in types:
            yield "target-cname"
        if not types or for_host and not types & {"A", "CNAME"}:
            yield "dangling"
