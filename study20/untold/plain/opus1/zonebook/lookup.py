"""What the name server would say."""

from collections import namedtuple

from names import parent
from records import canonical

OUTSIDE, REFERRAL, NXDOMAIN, FOUND = "outside", "referral", "nxdomain", "found"

# state: one of the above; records: those of the name (none if it exists
# without records), or the NS records of a referral.
Place = namedtuple("Place", "state records")


def find_place(zones, name):
    """Steps 1 to 3 of a lookup: where the name leads to."""
    zone = _zone_of(zones, name)
    if zone is None:
        return Place(OUTSIDE, [])

    delegation = []
    above = name
    while above != zone.apex:
        delegation = zone.owned(above, "NS") or delegation
        above = parent(above)
    if delegation:
        return Place(REFERRAL, delegation)

    if name in zone.existing:
        return Place(FOUND, zone.owned(name))
    nearest = name
    while nearest not in zone.existing:
        nearest = parent(nearest)
    wildcard = [record._replace(owner=name) for record in zone.owned("*." + nearest)]
    return Place(FOUND, wildcard) if wildcard else Place(NXDOMAIN, [])


def _zone_of(zones, name):
    while name:
        if name[:-1] in zones:
            return zones[name[:-1]]
        name = parent(name)
    return None


def look_up(zones, name, record_type):
    """Returns (records to print, result)."""
    output = []
    met = {name}
    while True:
        place = find_place(zones, name)
        if place.state == REFERRAL:
            return output + canonical(place.records), REFERRAL
        if place.state != FOUND:
            return output, place.state
        aliases = canonical(r for r in place.records if r.type == "CNAME")
        if not aliases or record_type == "CNAME":
            break
        output.append(aliases[0])
        name = aliases[0].target
        if name in met:
            return output, "loop"
        met.add(name)
    answer = canonical(r for r in place.records if r.type == record_type)
    return output + answer, "ok" if answer else "nodata"
