"""The commands. Each takes its arguments and options, prints its output and
returns the exit status."""

import store
from changes import Refused, parse_changes
from checks import check_zone, unreadable_finding
from errors import InputError
from formats import FORMATS
from lookup import look_up
from names import parse_complete
from records import canonical, parse_type


def check(*limits):
    zones, unreadable = store.load_zones()
    known = zones.keys() | unreadable.keys()
    for name in limits:
        _require_zone(name, known)
    findings = []
    for name in sorted(set(limits) or known):
        if name in unreadable:
            findings.append(unreadable_finding(name, unreadable[name]))
        else:
            findings += check_zone(zones[name], zones)
    for finding in findings:
        print(finding)
    errors = sum(finding.is_error for finding in findings)
    print("%d errors, %d warnings" % (errors, len(findings) - errors))
    return 1 if errors else 0


def lookup(name, record_type="A"):
    try:
        name = parse_complete(name if name.endswith(".") else name + ".")
    except ValueError:
        raise InputError("wrong name")
    record_type = _type_argument(record_type)
    records, result = look_up(store.load_readable_zones(), name, record_type)
    for record in records:
        print(record)
    print("result: " + result)
    return 0 if result == "ok" else 1


def show(name, types=(), layout="zone"):
    types = {_type_argument(word) for word in types}
    if layout not in FORMATS:
        raise InputError("unknown format " + layout)
    zones = store.load_readable_zones()
    _require_zone(name, zones)
    records = canonical(r for r in zones[name].records if not types or r.type in types)
    for line in FORMATS[layout](name, records):
        print(line)
    return 0


def apply(path, dry_run=False):
    before = store.load_readable_zones()
    operations = parse_changes(store.read_text(path), before)
    after = dict(before)
    try:
        for operation in operations:
            after[operation.zone] = operation.apply(after[operation.zone])
    except Refused as refusal:
        print(refusal)
        return 1

    changed = [name for name in sorted(after)
               if set(after[name].records) != set(before[name].records)]
    if not changed:
        print("nothing changed")
        return 0
    errors = [finding for name in changed for finding in check_zone(after[name], after)
              if finding.is_error]
    if errors:
        for finding in errors:
            print(finding)
        print("refused")
        return 1

    for name in changed:
        new = after[name].with_next_serial()
        serials = before[name].serial(), new.serial()
        differences = _differences(before[name], after[name])
        print("%s %d -> %d" % (name, *serials))
        for line in differences:
            print(line)
        if not dry_run:
            store.save_zone(new)
            store.append_history(name, ["change %d %d" % serials] + differences)
    return 0


def _differences(before, after):
    old, new = set(before.records), set(after.records)
    return (["- " + str(record) for record in canonical(old - new)]
            + ["+ " + str(record) for record in canonical(new - old)])


def _require_zone(name, known):
    if name not in known:
        raise InputError("no zone " + name)


def _type_argument(word):
    try:
        return parse_type(word)
    except ValueError:
        raise InputError("unknown type " + word)
