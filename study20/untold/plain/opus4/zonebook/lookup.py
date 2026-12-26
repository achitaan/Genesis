"""What the name server would answer."""
from collections import namedtuple

from names import parent

# status is outside, referral, nxdomain or found; records are the NS records
# for a referral, those of the name if it is found, and otherwise empty
Answer = namedtuple("Answer", "status records")


def find_zone(zones, name):
    """The Zone with the longest name that the name is in, or None."""
    while name:
        if name[:-1] in zones:
            return zones[name[:-1]]
        name = parent(name)
    return None


def find_records(zones, name):
    """The Answer for a name, without following a CNAME."""
    zone = find_zone(zones, name)
    if zone is None:
        return Answer("outside", [])
    delegation = _find_delegation(zone, name)
    if delegation:
        return Answer("referral", delegation)
    if name in zone.existing_names:
        return Answer("found", zone.records_of(name))
    above = parent(name)
    while above not in zone.existing_names:
        above = parent(above)
    records = [record._replace(owner=name) for record in zone.records_of("*." + above)]
    return Answer("found" if records else "nxdomain", records)


def _find_delegation(zone, name):
    """The NS records nearest to the apex, at the name or above it."""
    found = []
    while name != zone.apex:
        found = zone.records_of(name, "NS") or found
        name = parent(name)
    return found


def look_up(zones, name, kind):
    """Returns the output records and the word for the result."""
    output, visited = [], {name}
    while True:
        status, records = find_records(zones, name)
        if status != "found":
            return output + records, status
        aliases = [record for record in records if record.type == "CNAME"]
        if not aliases or kind == "CNAME":
            break
        output.append(aliases[0])
        name = aliases[0].target
        if name in visited:
            return output, "loop"
        visited.add(name)
    matching = [record for record in records if record.type == kind]
    return output + matching, "ok" if matching else "nodata"
