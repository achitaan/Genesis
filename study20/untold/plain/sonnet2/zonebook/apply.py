"""Carrying out the operations of a CHANGES file."""
from dataclasses import replace

from check import findings, has_bad_soa
from records import Record, order
import store


class Refusal(Exception):
    def __init__(self, lines):
        super().__init__(lines)
        self.lines = lines


def _add(zone, records, op):
    apex = zone + "."
    if (op.name, op.type, op.data) in records:
        return False
    ttl = op.ttl
    if ttl is None:
        same = [r.ttl for r in records.values() if r.owner == op.name and r.type == op.type]
        ttl = min(same) if same else next(
            r.ttl for r in records.values() if r.type == "SOA" and r.owner == apex)
    record = Record(op.name, ttl, op.type, op.data)
    records[record.key] = record
    return True


def _remove(records, op):
    gone = [key for key, r in records.items() if r.owner == op.name and r.type == op.type
            and (op.data is None or r.data == op.data)]
    for key in gone:
        del records[key]
    return bool(gone)


def _rename(zone, records, op):
    owners = {r.owner for r in records.values()}
    if op.name == zone + "." or op.name not in owners or op.new in owners:
        return False
    renamed = {}
    for record in records.values():
        if record.owner == op.name:
            record = record.with_owner(op.new)
        if record.target == op.name:
            record = record.with_target(op.new)
        if record.key in renamed:
            record = replace(record, ttl=min(record.ttl, renamed[record.key].ttl))
        renamed[record.key] = record
    records.clear()
    records.update(renamed)
    return True


def _perform(zone, records, op):
    if has_bad_soa(zone, records.values()):
        return False
    if op.verb == "add":
        return _add(zone, records, op)
    if op.verb == "remove":
        return _remove(records, op)
    return _rename(zone, records, op)


def apply(zones, operations, dry_run):
    """The lines to print; raises Refusal, and writes nothing then."""
    state = {zone: {r.key: r for r in records} for zone, records in zones.items()}
    for op in operations:
        if not _perform(op.zone, state[op.zone], op):
            raise Refusal(["line %d: refused" % op.line])
    changed = sorted(z for z in zones if set(zones[z]) != set(state[z].values()))
    if not changed:
        return ["nothing changed"]
    new_zones = {zone: list(records.values()) for zone, records in state.items()}
    errors = [line for line in findings(new_zones, {})
              if line.split(": ")[0] in changed and line.split(": ")[1] == "error"]
    if errors:
        raise Refusal(errors + ["refused"])
    output, writes = [], []
    for zone in changed:
        records = new_zones[zone]
        position = next(i for i, r in enumerate(records) if r.type == "SOA")
        soa = records[position]
        old_serial = soa.data[2]
        new_serial = (old_serial + 1) % 4294967296
        records[position] = replace(soa, data=soa.data[:2] + (new_serial,) + soa.data[3:])
        before = {r for r in zones[zone] if r.type != "SOA"}
        after = {r for r in records if r.type != "SOA"}
        difference = ["- %s" % r for r in sorted(before - after, key=order)]
        difference += ["+ %s" % r for r in sorted(after - before, key=order)]
        output += ["%s %d -> %d" % (zone, old_serial, new_serial)] + difference
        writes.append((zone, [str(r) for r in sorted(records, key=order)],
                       ["change %d %d" % (old_serial, new_serial)] + difference))
    if not dry_run:
        for zone, lines, history in writes:
            store.write_zone(zone, lines)
            store.append_history(zone, history)
    return output
