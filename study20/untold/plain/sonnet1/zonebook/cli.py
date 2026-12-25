"""Command line and the four commands."""
import sys

import applier
import changes_file
import checker
import formats
import names
import records
import resolver
import storage
from errors import InputError, Invalid

OPTIONS = {"check": (), "lookup": (), "show": ("--type", "--format"), "apply": ("--dry-run",)}


def parse_command_line(argv):
    if not argv or argv[0] not in OPTIONS:
        raise InputError("unknown or missing command")
    command, args, options = argv[0], [], {}
    rest = iter(argv[1:])
    for argument in rest:
        if not argument.startswith("--"):
            args.append(argument)
            continue
        if argument not in OPTIONS[command]:
            raise InputError("unknown option %s" % argument)
        if argument in options and argument != "--type":
            raise InputError("option %s given twice" % argument)
        if argument == "--dry-run":
            options[argument] = True
            continue
        value = next(rest, None)
        if value is None:
            raise InputError("option %s needs a value" % argument)
        options.setdefault(argument, []).append(value)
    low, high = {"check": (0, None), "lookup": (1, 2), "show": (1, 1), "apply": (1, 1)}[command]
    if len(args) < low or (high is not None and len(args) > high):
        raise InputError("missing or extra arguments")
    return command, args, options


def load_all():
    """All zones, which must be readable."""
    zones, bad = storage.load_zones()
    if bad:
        name = min(bad)
        raise InputError("zone %s is unreadable at line %d" % (name, bad[name]))
    return zones


def require_zone(name, known):
    if name not in known:
        raise InputError("no zone %s" % name)


def check(args, options):
    zones, bad = storage.load_zones()
    known = set(zones) | set(bad)
    for name in args:
        require_zone(name, known)
    found = checker.check(zones, bad, set(args) or known)
    errors = sum(severity == "error" for severity, _ in found)
    for _, line in found:
        print(line)
    print("%d errors, %d warnings" % (errors, len(found) - errors))
    return 1 if errors else 0


def lookup(args, options):
    try:
        text = args[0] if args[0].endswith(".") else args[0] + "."
        name = names.complete(text, ".")
        kind = records.type_name(args[1] if len(args) > 1 else "A")
    except Invalid as error:
        raise InputError(str(error))
    output, result = resolver.lookup(load_all(), name, kind)
    for record in output:
        print(record)
    print("result: %s" % result)
    return 0 if result == "ok" else 1


def show(args, options):
    try:
        kinds = {records.type_name(t) for t in options.get("--type", [])}
    except Invalid as error:
        raise InputError(str(error))
    form = options.get("--format", ["zone"])[0]
    if form not in formats.FORMATS:
        raise InputError("unknown format %s" % form)
    zones = load_all()
    require_zone(args[0], zones)
    shown = sorted((r for r in zones[args[0]].records if not kinds or r.type in kinds),
                   key=records.order)
    for line in formats.FORMATS[form](args[0], shown):
        print(line)
    return 0


def apply(args, options):
    zones = load_all()
    operations = changes_file.parse(storage.read(args[0]), zones)
    try:
        changed = applier.apply(zones, operations)
    except applier.Refused as refusal:
        print("\n".join(refusal.lines))
        return 1
    if not changed:
        print("nothing changed")
        return 0
    output, saved = [], []
    for zone, old, new, gone, added in changed:
        body = ["- " + str(r) for r in gone] + ["+ " + str(r) for r in added]
        output += ["%s %d -> %d" % (zone.name, old, new)] + body
        saved.append((zone, ["change %d %d" % (old, new)] + body))
    if not options.get("--dry-run"):
        storage.save(saved)
    print("\n".join(output))
    return 0


COMMANDS = {"check": check, "lookup": lookup, "show": show, "apply": apply}


def main(argv):
    sys.stdout.reconfigure(encoding="latin-1", errors="replace")
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    try:
        command, args, options = parse_command_line(argv)
        return COMMANDS[command](args, options)
    except InputError as error:
        print("zonebook: %s" % error, file=sys.stderr)
        return 2
