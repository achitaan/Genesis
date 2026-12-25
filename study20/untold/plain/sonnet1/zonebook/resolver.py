"""What the name server would say."""
import names
import records


def find_zone(zones, name):
    """The zone with the longest name that name is equal to or below."""
    while name:
        zone = zones.get(name[:-1])
        if zone is not None:
            return zone
        name = names.parent(name)
    return None


def locate(zones, name):
    """Steps 1 to 3 -> (result, records).

    result is "outside", "referral" (records: the NS), "nxdomain" or "found".
    """
    zone = find_zone(zones, name)
    if zone is None:
        return "outside", []
    servers = zone.delegation(name)
    if servers:
        return "referral", servers
    own = zone.records_of(name)
    if own is None:
        return "nxdomain", []
    return "found", own


def lookup(zones, name, kind):
    """-> (records to print, result)."""
    output, seen = [], {name}
    while True:
        result, found = locate(zones, name)
        if result == "referral":
            return output + sorted(found, key=records.order), result
        if result != "found":
            return output, result
        aliases = sorted((r for r in found if r.type == "CNAME"), key=records.order)
        if aliases and kind != "CNAME":
            output.append(aliases[0])
            name = aliases[0].target
            if name in seen:
                return output, "loop"
            seen.add(name)
            continue
        wanted = sorted((r for r in found if r.type == kind), key=records.order)
        return output + wanted, "ok" if wanted else "nodata"
