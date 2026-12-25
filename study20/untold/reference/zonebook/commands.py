"""The commands. Each returns (exit status, text for stdout)."""
import storage
from changes import Refused, difference, read_changes
from lookup import look_up
from model import parse_name, parse_type
from reports import FORMATS
from rules import check as find_findings


class InputError(Exception):
    """A usage or input error: status 2 and no output."""


def lines_text(lines):
    return "".join("%s\n" % line for line in lines)


def readable_store():
    store = storage.Store()
    if store.unreadable:
        raise InputError("unreadable zones: " + ", ".join(sorted(store.unreadable)))
    return store


def zone_named(store, name):
    if name not in store.names():
        raise InputError("no zone " + name)
    return store.zones[name]


def check(arguments, options):
    store = storage.Store()
    for name in arguments:
        if name not in store.names():
            raise InputError("no zone " + name)
    findings = [finding for finding in find_findings(store.zones, store.unreadable)
                if not arguments or finding.zone in arguments]
    errors = sum(finding.is_error for finding in findings)
    total = "%d errors, %d warnings" % (errors, len(findings) - errors)
    return (1 if errors else 0), lines_text(findings + [total])


def lookup(arguments, options):
    name = arguments[0] if arguments[0].endswith(".") else arguments[0] + "."
    name = parse_name(name)
    type_ = parse_type(arguments[1]) if len(arguments) > 1 else "A"
    result, records = look_up(readable_store().zones, name, type_)
    return (0 if result == "ok" else 1), lines_text(records + ["result: " + result])


def show(arguments, options):
    zone = zone_named(readable_store(), arguments[0])
    types = [parse_type(text) for text in options["--type"]]
    write = FORMATS.get("zone" if options["--format"] is None else options["--format"])
    if write is None:
        raise InputError("unknown format")
    return 0, write(zone.name, [record for record in zone.sorted()
                                if not types or record.type in types])


def apply(arguments, options):
    store = readable_store()
    operations = read_changes(storage.read_text(arguments[0]), store.names())
    zones = {name: zone.copy() for name, zone in store.zones.items()}
    try:
        for operation in operations:
            operation.carry_out(zones[operation.zone_name])
    except Refused as error:
        return 1, lines_text([error])
    changed = [name for name in zones if difference(store.zones[name], zones[name])]
    errors = [finding for finding in find_findings(zones)
              if finding.is_error and finding.zone in changed]
    if errors:
        return 1, lines_text(errors + ["refused"])
    if not changed:
        return 0, "nothing changed\n"
    report = []
    for name in sorted(changed):
        lines = difference(store.zones[name], zones[name])
        serials = zones[name].raise_serial()
        report += ["%s %d -> %d" % ((name,) + serials)] + lines
        if not options["--dry-run"]:
            storage.save_zone(zones[name])
            storage.append_history(name, lines_text(["change %d %d" % serials] + lines))
    return 0, lines_text(report)


# command -> (function, fewest arguments, most arguments, {option: kind})
FLAG, VALUE, LIST = "flag", "value", "list"
COMMANDS = {
    "check": (check, 0, None, {}),
    "lookup": (lookup, 1, 2, {}),
    "show": (show, 1, 1, {"--type": LIST, "--format": VALUE}),
    "apply": (apply, 1, 1, {"--dry-run": FLAG}),
}
