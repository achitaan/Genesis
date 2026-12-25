"""What the name server would say."""
import names
import records


class Server:
    def __init__(self, all_zones):
        self.zones = {}  # apex -> (records by owner, names that exist)
        for zone in all_zones:
            owners = zone.by_owner()
            existing = {zone.apex}
            for owner in owners:
                while owner not in existing and names.within(owner, zone.apex):
                    existing.add(owner)
                    owner = names.parent(owner)
            self.zones[zone.apex] = (owners, existing)

    def find(self, name):
        """Steps 1 to 3: return (result, records).

        result is 'outside', 'referral', 'nxdomain' or None; for None the
        records are those of the name (perhaps none).
        """
        labels = name[:-1].split('.')
        suffixes = ['.'.join(labels[i:]) + '.' for i in range(len(labels))]
        apex = next((s for s in suffixes if s in self.zones), None)
        if apex is None:
            return 'outside', []
        owners, existing = self.zones[apex]
        below = suffixes[:suffixes.index(apex)]
        for cut in reversed(below):
            delegation = [r for r in owners.get(cut, []) if r.type == 'NS']
            if delegation:
                return 'referral', delegation
        if name in existing:
            return None, owners.get(name, [])
        encloser = next(s for s in suffixes if s in existing)
        wildcard = owners.get('*.' + encloser, [])
        if not wildcard:
            return 'nxdomain', []
        return None, [records.Record(name, r.ttl, r.type, r.data) for r in wildcard]

    def lookup(self, name, kind):
        """Return (the output records, the result)."""
        output, seen = [], {name}
        while True:
            result, found = self.find(name)
            if result == 'referral':
                return output + records.canonical(found), result
            if result:
                return output, result
            aliases = [r for r in found if r.type == 'CNAME']
            if aliases and kind != 'CNAME':
                first = records.canonical(aliases)[0]
                output.append(first)
                name = first.target
                if name in seen:
                    return output, 'loop'
                seen.add(name)
                continue
            found = records.canonical(r for r in found if r.type == kind)
            return output + found, 'ok' if found else 'nodata'
