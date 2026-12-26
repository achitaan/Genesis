"""Finding mistakes in zones."""
from typing import NamedTuple

from lookup import Resolver
from names import name_key
from records import TARGET_TYPES

# All kinds of findings about names, in the order in which they are listed.
KINDS = ["soa", "no-ns", "cname-mix", "target-cname", "dangling", "ttl-mix"]
WARNINGS = {"ttl-mix"}


class Finding(NamedTuple):
    zone: str
    is_error: bool
    text: str

    def __str__(self):
        return f"{self.zone}: {'error' if self.is_error else 'warning'}: {self.text}"


def check_zones(zones, unreadable, chosen):
    """The findings of the chosen zones; zones and unreadable are those of zones.load_zones."""
    resolver = Resolver(zones)
    findings = []
    for name in sorted(chosen):
        if name in unreadable:
            findings.append(Finding(name, True, f"unreadable line {unreadable[name]}"))
            continue
        found = set(_check_zone(zones[name], resolver))
        for kind, owner, *more in sorted(found, key=_order):
            findings.append(Finding(name, kind not in WARNINGS, " ".join([kind, owner, *more])))
    return findings


def _order(item):
    return name_key(item[1]), KINDS.index(item[0]), item[-1]


def _check_zone(zone, resolver):
    """Yields (kind, owner) or (kind, owner, last field), perhaps repeatedly."""
    if zone.soa() is None:
        yield "soa", zone.apex
    if not zone.records_of(zone.apex, "NS"):
        yield "no-ns", zone.apex
    for owner in zone.owners():
        records = zone.records_of(owner)
        if len(records) > 1 and any(record.type == "CNAME" for record in records):
            yield "cname-mix", owner
        ttls = {}
        for record in records:
            if ttls.setdefault(record.type, record.ttl) != record.ttl:
                yield "ttl-mix", owner, record.type
            if record.type in TARGET_TYPES:
                for kind in _check_target(record, resolver):
                    yield kind, owner, record.target


def _check_target(record, resolver):
    result, found = resolver.find(record.target)
    if result in ("outside", "referral"):
        return
    types = {other.type for other in found}
    needs_address = record.type != "CNAME"
    if needs_address and "CNAME" in types:
        yield "target-cname"
    if not types or needs_address and not types & {"A", "CNAME"}:
        yield "dangling"
