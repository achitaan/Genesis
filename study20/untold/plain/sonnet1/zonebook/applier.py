"""Carrying out the operations of a CHANGES file."""
import checker
import records
from records import Record
from zone import Zone


class Refused(Exception):
    """The message lines to print."""

    def __init__(self, lines):
        super().__init__(lines)
        self.lines = lines


def add(zone, op):
    record = Record(op.name, op.ttl, op.kind, op.data)
    if any(r.key == record.key for r in zone.records):
        return None
    if record.ttl is None:
        same = [r.ttl for r in zone.owned.get(op.name, ()) if r.type == op.kind]
        record = record._replace(ttl=min(same) if same else zone.soa_records()[0].ttl)
    return zone.records + [record]


def remove(zone, op):
    def gone(r):
        return r.owner == op.name and r.type == op.kind and op.data in (None, r.data)

    kept = [r for r in zone.records if not gone(r)]
    return kept if len(kept) < len(zone.records) else None


def rename(zone, op):
    old, new = op.name, op.new
    if old == zone.apex or old not in zone.owned or new in zone.owned:
        return None
    result = {}
    for record in zone.records:
        if record.owner == old:
            record = record._replace(owner=new)
        if record.type in records.WITH_TARGET and record.target == old:
            record = record._replace(data=record.data[:-1] + (new,))
        previous = result.get(record.key)
        if previous is None or record.ttl < previous.ttl:
            result[record.key] = record
    return list(result.values())


ACTIONS = {"add": add, "remove": remove, "rename": rename}


def differences(before, after):
    """(gone, new) records, without the SOA, in canonical order."""
    old = {r for r in before.records if r.type != "SOA"}
    new = {r for r in after.records if r.type != "SOA"}
    return sorted(old - new, key=records.order), sorted(new - old, key=records.order)


def raise_serial(zone):
    """-> (zone with the next serial, old serial, new serial)."""
    soa = zone.soa_records()[0]
    old = int(soa.data[2])
    new = (old + 1) % (records.MAX_SERIAL + 1)
    newer = soa._replace(data=soa.data[:2] + (str(new),) + soa.data[3:])
    return Zone(zone.name, [newer if r == soa else r for r in zone.records]), old, new


def apply(zones, operations):
    """-> [(new zone, old serial, new serial, gone, new)] for the changed zones."""
    state = dict(zones)
    for op in operations:
        zone = state[op.zone]
        if op.word == "zone":
            result = zone.records if zone.has_good_soa() else None
        else:
            result = ACTIONS[op.word](zone, op)
        if result is None:
            raise Refused(["line %d: refused" % op.line])
        state[op.zone] = Zone(zone.name, result)

    changed = sorted(n for n in state if set(state[n].records) != set(zones[n].records))
    errors = [line for severity, line in checker.check(state, {}, changed) if severity == "error"]
    if errors:
        raise Refused(errors + ["refused"])
    result = []
    for name in changed:
        newer, old, new = raise_serial(state[name])
        result.append((newer, old, new) + differences(zones[name], state[name]))
    return result
