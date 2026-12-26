"""What the name server would answer."""
from model import is_below, is_within, parent_of


def zone_for(zones, name):
    """The zone with the longest name that holds `name`, or None."""
    return max((zone for zone in zones.values() if is_within(name, zone.apex)),
               key=lambda zone: len(zone.name), default=None)


def delegation(zone, name):
    """The NS records of the topmost delegation at or above the name."""
    found = []
    while is_below(name, zone.apex):
        found = zone.of(name, "NS") or found
        name = parent_of(name)
    return found


def find(zones, name):
    """One step without following CNAMEs: (state, records).

    The state is outside, referral, nxdomain or found.
    """
    zone = zone_for(zones, name)
    if zone is None:
        return "outside", []
    servers = delegation(zone, name)
    if servers:
        return "referral", servers
    if zone.exists(name):
        return "found", zone.of(name)
    above = parent_of(name)
    while not zone.exists(above):
        above = parent_of(above)
    records = [record.with_(owner=name) for record in zone.of("*." + above)]
    return ("found" if records else "nxdomain"), records


def look_up(zones, name, type_):
    """The complete lookup: (result, output records)."""
    output = []
    seen = set()
    while name not in seen:
        seen.add(name)
        state, records = find(zones, name)
        if state != "found":
            return state, output + records
        aliases = [record for record in records if record.type == "CNAME"]
        if type_ == "CNAME" or not aliases:
            wanted = [record for record in records if record.type == type_]
            return ("ok" if wanted else "nodata"), output + wanted
        output.append(aliases[0])
        name = aliases[0].target
    return "loop", output
