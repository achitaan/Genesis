"""The findings of check."""
import names
from lookup import Server

KINDS = ('soa', 'no-ns', 'cname-mix', 'target-cname', 'dangling', 'ttl-mix')


def zone_findings(zone, server):
    """Yield (owner, kind, the fields after the kind)."""
    if zone.soa() is None:
        yield zone.apex, 'soa', (zone.apex,)
    owners = zone.by_owner()
    if not any(r.type == 'NS' for r in owners.get(zone.apex, [])):
        yield zone.apex, 'no-ns', (zone.apex,)
    for owner, found in owners.items():
        if len(found) > 1 and any(r.type == 'CNAME' for r in found):
            yield owner, 'cname-mix', (owner,)
        ttls = {}
        for record in found:
            ttls.setdefault(record.type, set()).add(record.ttl)
        for kind, values in ttls.items():
            if len(values) > 1:
                yield owner, 'ttl-mix', (owner, kind)
        for record in found:
            if record.target is None:
                continue
            result, at_target = server.find(record.target)
            if result in ('outside', 'referral'):
                continue
            types = {r.type for r in at_target}
            server_name = record.type != 'CNAME'  # NS and MX
            if server_name and 'CNAME' in types:
                yield owner, 'target-cname', (owner, record.target)
            if not types or (server_name and not types & {'A', 'CNAME'}):
                yield owner, 'dangling', (owner, record.target)


def findings(good, bad, chosen):
    """The findings for the chosen zones, in order: a list of (is error, line)."""
    server = Server(good.values())
    result = []
    for name in sorted(chosen):
        if name in bad:
            result.append((True, '%s: error: unreadable line %d' % (name, bad[name])))
            continue
        found = sorted(set(zone_findings(good[name], server)),
                       key=lambda f: (names.order(f[0]), KINDS.index(f[1]), f[2][-1]))
        for _, kind, fields in found:
            error = kind != 'ttl-mix'
            level = 'error' if error else 'warning'
            result.append((error, '%s: %s: %s %s' % (name, level, kind, ' '.join(fields))))
    return result
