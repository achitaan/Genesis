"""What the name server would say."""
from names import is_within, parent


class Resolver:
    """Looks names up in zones, which must not change meanwhile."""

    def __init__(self, zones):
        self.zones = {zone.apex: zone for zone in zones.values()}
        self._existing = {}     # apex -> names that own records or are above such names

    def find(self, name):
        """Steps 1 to 3 of a lookup: (result or None, records in canonical order)."""
        zone = self._zone_of(name)
        if zone is None:
            return "outside", []
        delegation = self._delegation(zone, name)
        if delegation:
            return "referral", delegation
        existing = self._existing_names(zone)
        if name in existing:
            return None, zone.records_of(name)
        above = parent(name)
        while above not in existing:
            above = parent(above)
        records = [record._replace(owner=name) for record in zone.records_of("*." + above)]
        return (None if records else "nxdomain"), records

    def lookup(self, name, record_type):
        """(result, records to be printed)."""
        output = []
        met = {name}
        while True:
            result, records = self.find(name)
            if result:
                return result, output + records
            aliases = [record for record in records if record.type == "CNAME"]
            if not aliases or record_type == "CNAME":
                records = [record for record in records if record.type == record_type]
                return ("ok" if records else "nodata"), output + records
            output.append(aliases[0])
            name = aliases[0].target
            if name in met:
                return "loop", output
            met.add(name)

    def _zone_of(self, name):
        while name:
            if name in self.zones:
                return self.zones[name]
            name = parent(name)
        return None

    @staticmethod
    def _delegation(zone, name):
        """The NS records of the name nearest to the apex that has some, from name upwards."""
        found = []
        while name != zone.apex:
            found = zone.records_of(name, "NS") or found
            name = parent(name)
        return found

    def _existing_names(self, zone):
        if zone.apex not in self._existing:
            names = {zone.apex}
            for owner in zone.owners():
                while owner not in names and is_within(owner, zone.apex):
                    names.add(owner)
                    owner = parent(owner)
            self._existing[zone.apex] = names
        return self._existing[zone.apex]
