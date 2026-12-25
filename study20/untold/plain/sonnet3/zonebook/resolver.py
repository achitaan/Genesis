"""Answering what the name server would say."""
import names
import records


class Zone:
    def __init__(self, apex, found):
        self.apex = apex
        self.owners = {}
        for record in records.ordered(found):
            self.owners.setdefault(record.owner, []).append(record)
        # every name that owns records or has one below it that does
        self.existing = {apex}
        for owner in self.owners:
            while owner not in self.existing and names.at_or_below(owner, apex):
                self.existing.add(owner)
                owner = names.parent(owner)

    def records_of(self, name, kind):
        return [r for r in self.owners.get(name, []) if r.type == kind]

    def delegation(self, name):
        """The NS records of the referral for name, if there is one."""
        found = []
        while name != self.apex:
            found = self.records_of(name, "NS") or found
            name = names.parent(name)
        return found

    def find(self, name):
        """The records of name (step 3), or None if it does not exist."""
        if name in self.existing:
            return self.owners.get(name, [])
        above = names.parent(name)
        while above not in self.existing:
            above = names.parent(above)
        source = self.owners.get("*." + above)
        if source is None:
            return None
        return [r._replace(owner=name) for r in source]


class Resolver:
    def __init__(self, zones):
        """zones: zone name -> records."""
        self.zones = {zone + ".": Zone(zone + ".", found) for zone, found in zones.items()}

    def zone_of(self, name):
        while name:
            if name in self.zones:
                return self.zones[name]
            name = names.parent(name)
        return None

    def step(self, name):
        """Steps 1 to 3: (result, records), result None if name has records."""
        zone = self.zone_of(name)
        if zone is None:
            return "outside", []
        referral = zone.delegation(name)
        if referral:
            return "referral", referral
        found = zone.find(name)
        if found is None:
            return "nxdomain", []
        return None, found

    def lookup(self, name, kind):
        """Returns (records to print, result)."""
        output = []
        seen = {name}
        while True:
            result, found = self.step(name)
            if result:
                return output + found, result
            aliases = [r for r in found if r.type == "CNAME"]
            if aliases and kind != "CNAME":
                output.append(aliases[0])
                name = aliases[0].data[0]
                if name in seen:
                    return output, "loop"
                seen.add(name)
                continue
            wanted = [r for r in found if r.type == kind]
            return output + wanted, "ok" if wanted else "nodata"
