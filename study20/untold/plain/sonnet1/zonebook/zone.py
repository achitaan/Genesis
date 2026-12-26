"""A zone: its records and the questions about one zone."""
import names


class Zone:
    def __init__(self, name, records):
        self.name = name  # ZONE, without final dot
        self.apex = name + "."
        self.records = list(records)
        self.owned = {}  # owner -> records
        self.existing = {self.apex}
        for record in self.records:
            self.owned.setdefault(record.owner, []).append(record)
        for owner in self.owned:
            while owner not in self.existing:
                self.existing.add(owner)
                owner = names.parent(owner)

    def soa_records(self):
        return [r for r in self.records if r.type == "SOA"]

    def has_good_soa(self):
        soa = self.soa_records()
        return len(soa) == 1 and soa[0].owner == self.apex

    def delegation(self, name):
        """The NS records of the cut nearest to the apex at or above name."""
        found = []
        while name != self.apex:
            servers = [r for r in self.owned.get(name, ()) if r.type == "NS"]
            found = servers or found
            name = names.parent(name)
        return found

    def records_of(self, name):
        """The records of a name, wildcards applied; None if there is no such name."""
        if name in self.existing:
            return self.owned.get(name, [])
        above = names.parent(name)
        while above not in self.existing:
            above = names.parent(above)
        matching = self.owned.get("*." + above)
        if not matching:
            return None
        return [record._replace(owner=name) for record in matching]
