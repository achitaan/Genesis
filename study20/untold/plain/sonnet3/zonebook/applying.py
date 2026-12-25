"""The command apply."""
import changes
import checker
import records
import store


def new_serial(found):
    """The records with the serial raised, and the old and new serial."""
    result = []
    for record in found:
        if record.type == "SOA":
            old = record.data[2]
            new = (old + 1) % 4294967296
            record = record._replace(data=record.data[:2] + (new,) + record.data[3:])
        result.append(record)
    return result, old, new


def differences(before, after):
    lines = []
    for sign, these, others in (("-", before, after), ("+", after, before)):
        only = set(these) - set(others)
        lines += ["%s %s" % (sign, records.canonical(r))
                  for r in records.ordered(only) if r.type != "SOA"]
    return lines


def apply(zones, operations, dry_run):
    """Prints the outcome and returns the status."""
    try:
        after = changes.carry_out(operations, zones)
    except changes.Refused as refusal:
        print("line %d: refused" % refusal.line)
        return 1
    changed = sorted(zone for zone in zones if set(zones[zone]) != set(after[zone]))
    if not changed:
        print("nothing changed")
        return 0
    lines, _, _ = checker.check(after, {}, changed)
    errors = [line for zone in changed for line in lines
              if line.startswith(zone + ": error: ")]
    if errors:
        print("\n".join(errors))
        print("refused")
        return 1
    outcome = []
    for zone in changed:
        found, old, new = new_serial(after[zone])
        block = differences(zones[zone], found)
        print("\n".join(["%s %d -> %d" % (zone, old, new)] + block))
        outcome.append((zone, found, ["change %d %d" % (old, new)] + block))
    if not dry_run:
        for zone, found, block in outcome:
            store.save_zone(zone, found, block)
    return 0
