"""The findings of check."""
from dataclasses import dataclass

import names
from lookup import Server

KINDS = ["soa", "no-ns", "cname-mix", "target-cname", "dangling", "ttl-mix"]


@dataclass(frozen=True)
class Finding:
    zone: str
    owner: str
    kind: str
    last: str  # the target or type; the owner for kinds that have nothing else

    @property
    def is_error(self):
        return self.kind != "ttl-mix"

    def sort_key(self):
        return (self.zone, names.order_key(self.owner), KINDS.index(self.kind), self.last)

    def __str__(self):
        words = [self.owner] if self.kind in ("soa", "no-ns", "cname-mix") else [self.owner, self.last]
        level = "error" if self.is_error else "warning"
        return "%s: %s: %s %s" % (self.zone, level, self.kind, " ".join(words))


def has_bad_soa(zone, records):
    soa = [r for r in records if r.type == "SOA"]
    return len(soa) != 1 or soa[0].owner != zone + "."


def _missing(server, record):
    result, found = server.step(record.target)
    if result == "nxdomain":
        return True
    if result:
        return False
    if record.type == "CNAME":
        return not found
    return not any(r.type in ("A", "CNAME") for r in found)


def _zone_findings(server, zone, records):
    apex = zone + "."
    found = set()

    def add(kind, owner, last=None):
        found.add(Finding(zone, owner, kind, last or owner))

    if has_bad_soa(zone, records):
        add("soa", apex)
    if not any(r.type == "NS" and r.owner == apex for r in records):
        add("no-ns", apex)
    by_owner, ttls = {}, {}
    for record in records:
        by_owner.setdefault(record.owner, []).append(record)
        ttls.setdefault((record.owner, record.type), set()).add(record.ttl)
    for owner, owned in by_owner.items():
        if len(owned) > 1 and any(r.type == "CNAME" for r in owned):
            add("cname-mix", owner)
    for (owner, rtype), values in ttls.items():
        if len(values) > 1:
            add("ttl-mix", owner, rtype)
    for record in records:
        if record.target is None:
            continue
        if record.type != "CNAME":
            result, targets = server.step(record.target)
            if not result and any(r.type == "CNAME" for r in targets):
                add("target-cname", record.owner, record.target)
        if _missing(server, record):
            add("dangling", record.owner, record.target)
    return found


def findings(zones, unreadable):
    """All findings, in the order in which they are printed."""
    server = Server(zones)
    result = []
    for zone in sorted([*zones, *unreadable]):
        if zone in unreadable:
            result.append("%s: error: unreadable line %d" % (zone, unreadable[zone]))
        else:
            found = _zone_findings(server, zone, zones[zone])
            result.extend(str(f) for f in sorted(found, key=Finding.sort_key))
    return result
