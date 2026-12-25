"""The findings of check."""
import names
import records
import resolver

CODES = ("soa", "no-ns", "cname-mix", "target-cname", "dangling", "ttl-mix")
WARNINGS = ("ttl-mix",)


def target_findings(zones, record):
    """The codes that apply to the target of an NS, MX or CNAME record."""
    result, found = resolver.locate(zones, record.target)
    if result in ("outside", "referral"):
        return []
    codes = []
    kinds = {r.type for r in found}
    if record.type != "CNAME" and "CNAME" in kinds:
        codes.append("target-cname")
    if not found or (record.type != "CNAME" and not kinds & {"A", "CNAME"}):
        codes.append("dangling")
    return codes


def findings(zones, zone):
    """[(severity, line)] of one readable zone, in order."""
    found = set()  # (owner, code, last field)
    if not zone.has_good_soa():
        found.add((zone.apex, "soa", ""))
    if not any(r.type == "NS" for r in zone.owned.get(zone.apex, ())):
        found.add((zone.apex, "no-ns", ""))
    for owner, own in zone.owned.items():
        if len(own) > 1 and any(r.type == "CNAME" for r in own):
            found.add((owner, "cname-mix", ""))
        ttls = {}
        for record in own:
            ttls.setdefault(record.type, set()).add(record.ttl)
            if record.type in records.WITH_TARGET:
                for code in target_findings(zones, record):
                    found.add((owner, code, record.target))
        for kind, values in ttls.items():
            if len(values) > 1:
                found.add((owner, "ttl-mix", kind))

    result = []
    for owner, code, last in sorted(
            found, key=lambda f: (names.sort_key(f[0]), CODES.index(f[1]), f[2])):
        severity = "warning" if code in WARNINGS else "error"
        parts = ["%s: %s: %s %s" % (zone.name, severity, code, owner), last]
        result.append((severity, " ".join(p for p in parts if p)))
    return result


def check(zones, bad, selected):
    """[(severity, line)] for the selected zone names, in ASCII order."""
    result = []
    for name in sorted(selected):
        if name in bad:
            result.append(("error", "%s: error: unreadable line %d" % (name, bad[name])))
        else:
            result.extend(findings(zones, zones[name]))
    return result
