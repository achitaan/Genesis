"""The commands. Each returns the lines to print and the exit status."""
import store
from changes import Draft, Refused, parse_changes
from checks import check_zone
from errors import FormError, InputError
from formats import FORMATS
from lookup import look_up
from names import complete_name
from records import parse_type
from zone import Zone


def _read_type(text):
    try:
        return parse_type(text)
    except FormError:
        raise InputError()


def check(names):
    zones, unreadable = store.load_zones()
    if any(name not in zones and name not in unreadable for name in names):
        raise InputError()
    lines = []
    errors = warnings = 0
    for name in sorted(set(names) or {*zones, *unreadable}):
        if name in unreadable:
            lines.append("%s: error: unreadable line %d" % (name, unreadable[name]))
            errors += 1
            continue
        for finding in check_zone(zones[name], zones):
            lines.append(str(finding))
            if finding.is_error:
                errors += 1
            else:
                warnings += 1
    lines.append("%d errors, %d warnings" % (errors, warnings))
    return lines, 1 if errors else 0


def lookup(name, type_text="A"):
    kind = _read_type(type_text)
    try:
        if name == "@":  # stands for the origin in files only
            raise FormError()
        name = complete_name(name if name.endswith(".") else name + ".", "")
    except FormError:
        raise InputError()
    records, result = look_up(store.load_readable_zones(), name, kind)
    lines = [str(record) for record in records]
    return lines + ["result: " + result], 0 if result == "ok" else 1


def show(name, type_texts, form):
    kinds = {_read_type(text) for text in type_texts}
    if form not in FORMATS:
        raise InputError()
    zones = store.load_readable_zones()
    if name not in zones:
        raise InputError()
    records = [record for record in zones[name].records
               if not kinds or record.type in kinds]
    return FORMATS[form](name, records), 0


def apply(path, dry_run):
    zones = store.load_readable_zones()
    operations = parse_changes(store.read_text(path), zones)
    drafts = {}
    for operation in operations:
        name = operation.zone_name
        if name not in drafts:
            drafts[name] = Draft(zones[name])
        try:
            operation.apply(drafts[name])
        except Refused:
            return ["line %d: refused" % operation.line], 1
    changed = {}
    for name in sorted(drafts):
        zone = Zone(name, drafts[name].records.values())
        if zone.records != zones[name].records:
            changed[name] = zone
    if not changed:
        return ["nothing changed"], 0
    new_zones = {**zones, **changed}
    errors = [str(finding) for zone in changed.values()
              for finding in check_zone(zone, new_zones) if finding.is_error]
    if errors:
        return errors + ["refused"], 1
    lines = []
    for name, zone in changed.items():
        new = zone.with_next_serial()
        difference = _difference(zones[name], zone)
        lines += ["%s %d -> %d" % (name, zone.serial, new.serial)] + difference
        if not dry_run:
            store.save_zone(new)
            store.append_history(
                name, ["change %d %d" % (zone.serial, new.serial)] + difference)
    return lines, 0


def _difference(old, new):
    """The lines for the records that are gone and those that are new."""
    before, after = set(old.records), set(new.records)
    return (["- " + str(record) for record in old.records if record not in after]
            + ["+ " + str(record) for record in new.records if record not in before])
