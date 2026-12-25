"""What a name server with these zones would answer."""

from records import is_within

OK = "ok"
OUTSIDE = "outside"
REFERRAL = "referral"
NO_NAME = "nxdomain"
NO_DATA = "nodata"
LOOP = "loop"


def find_records(zones, name):
    """Steps 1 to 3 of a lookup: return a result and records.

    The result is OUTSIDE, REFERRAL (with the NS records), NO_NAME, or OK with the records
    of the name, which may be none.
    """
    zone = _zone_of(zones, name)
    if zone is None:
        return OUTSIDE, []
    for above in _names_below_apex(name, zone.apex):
        delegation = zone.owned_by(above, "NS")
        if delegation:
            return REFERRAL, delegation
    if zone.exists(name):
        return OK, zone.owned_by(name)
    nearest = name
    while not zone.exists(nearest):
        nearest = _parent(nearest)
    records = [record._replace(owner=name) for record in zone.owned_by(f"*.{nearest}")]
    return (OK if records else NO_NAME), records


def look_up(zones, name, type_):
    """Return the result and the records to print."""
    output = []
    visited = set()
    while True:
        visited.add(name)
        result, records = find_records(zones, name)
        if result != OK:
            return result, output + records
        aliases = [record for record in records if record.type == "CNAME"]
        if not aliases or type_ == "CNAME":
            found = [record for record in records if record.type == type_]
            return (OK if found else NO_DATA), output + found
        output.append(aliases[0])
        name = aliases[0].target
        if name in visited:
            return LOOP, output


def _parent(name):
    return name.partition(".")[2]


def _zone_of(zones, name):
    """The zone with the longest name that this name is equal to or below."""
    while name:
        zone = zones.get(name[:-1])
        if zone:
            return zone
        name = _parent(name)
    return None


def _names_below_apex(name, apex):
    """The name and the names above it that are below the apex, the nearest to it first."""
    names = []
    while name != apex and is_within(name, apex):
        names.append(name)
        name = _parent(name)
    return reversed(names)
