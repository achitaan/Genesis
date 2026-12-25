"""What the name server would say."""
import names


class Zone:
    """The records of one zone, indexed by owner."""

    def __init__(self, zone, records):
        self.apex = zone + "."
        self.owned = {}
        for record in records:
            self.owned.setdefault(record.owner, []).append(record)
        self.exists = {self.apex}
        for owner in self.owned:
            while owner not in self.exists:
                self.exists.add(owner)
                owner = names.parent(owner)

    def of_type(self, name, rtype):
        return [r for r in self.owned.get(name, []) if r.type == rtype]

    def delegation(self, name):
        """NS records of the delegation nearest to the apex at or above name."""
        below = []
        while name != self.apex:
            below.append(name)
            name = names.parent(name)
        for candidate in reversed(below):
            found = self.of_type(candidate, "NS")
            if found:
                return found
        return []

    def records_of(self, name):
        """The records that count for name; None if it does not exist."""
        if name in self.exists:
            return self.owned.get(name, [])
        above = names.parent(name)
        while above not in self.exists:
            above = names.parent(above)
        found = self.owned.get("*." + above)
        if found is None:
            return None
        return [record.with_owner(name) for record in found]


class Server:
    def __init__(self, zones):
        """zones: zone name -> records."""
        self.zones = {zone + ".": Zone(zone, records) for zone, records in zones.items()}

    def find(self, name):
        """The longest zone that name is in, or None."""
        while name:
            if name in self.zones:
                return self.zones[name]
            name = names.parent(name)
        return None

    def step(self, name):
        """Steps 1 to 3: (result or None, records of the delegation or the name)."""
        zone = self.find(name)
        if zone is None:
            return "outside", []
        delegation = zone.delegation(name)
        if delegation:
            return "referral", delegation
        found = zone.records_of(name)
        if found is None:
            return "nxdomain", []
        return None, found

    def lookup(self, name, rtype, order):
        """(records to print, result)."""
        output, seen = [], set()
        while True:
            result, found = self.step(name)
            if result:
                return output + sorted(found, key=order), result
            aliases = sorted((r for r in found if r.type == "CNAME"), key=order)
            if aliases and rtype != "CNAME":
                output.append(aliases[0])
                seen.add(name)
                name = aliases[0].target
                if name in seen:
                    return output, "loop"
                continue
            matching = sorted((r for r in found if r.type == rtype), key=order)
            return output + matching, "ok" if matching else "nodata"
