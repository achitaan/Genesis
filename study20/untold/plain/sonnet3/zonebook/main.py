#!/usr/bin/env python3
"""zonebook: look after name server zones (see zonebook.txt)."""
import sys

import applying
import changes
import checker
import names
import records
import show
import store
from errors import Invalid, UsageError
from resolver import Resolver

# command -> (fewest arguments, most, options: name -> takes a value)
COMMANDS = {
    "check": (0, None, {}),
    "lookup": (1, 2, {}),
    "show": (1, 1, {"--type": True, "--format": True}),
    "apply": (1, 1, {"--dry-run": False}),
}


def parse_command_line(argv):
    if not argv or argv[0] not in COMMANDS:
        raise UsageError("unknown or missing command")
    fewest, most, known = COMMANDS[argv[0]]
    args, options, types = [], {}, []
    rest = iter(argv[1:])
    for arg in rest:
        if not arg.startswith("--"):
            args.append(arg)
            continue
        if arg not in known:
            raise UsageError("unknown option %s" % arg)
        value = True
        if known[arg]:
            value = next(rest, None)
            if value is None:
                raise UsageError("missing value for %s" % arg)
        if arg == "--type":
            types.append(valid_type(value))
        elif arg in options:
            raise UsageError("%s given twice" % arg)
        else:
            options[arg] = value
    if len(args) < fewest or (most is not None and len(args) > most):
        raise UsageError("wrong number of arguments")
    if options.get("--format", "zone") not in ("zone", "csv", "json"):
        raise UsageError("unknown format")
    return argv[0], args, options, types


def valid_type(word):
    if not word.isascii() or word.upper() not in records.TYPES:
        raise UsageError("unknown type %s" % word)
    return word.upper()


def valid_name(word):
    try:
        return names.complete(word if word.endswith(".") else word + ".")
    except Invalid:
        raise UsageError("bad name %s" % word)


def require_zones(wanted, zones, unreadable):
    for zone in wanted:
        if zone not in zones and zone not in unreadable:
            raise UsageError("no zone %s" % zone)


def run(argv):
    command, args, options, types = parse_command_line(argv)
    if command == "lookup":
        name = valid_name(args[0])
        kind = valid_type(args[1]) if len(args) > 1 else "A"
    zones, unreadable = store.load_zones()
    if command == "check":
        require_zones(args, zones, unreadable)
        lines, errors, warnings = checker.check(
            zones, unreadable, set(args) or set(zones) | set(unreadable))
        lines.append("%d errors, %d warnings" % (errors, warnings))
        print("\n".join(lines))
        return 1 if errors else 0
    if unreadable:
        raise UsageError("unreadable zone %s" % min(unreadable))
    if command == "lookup":
        found, result = Resolver(zones).lookup(name, kind)
        for record in found:
            print(records.canonical(record))
        print("result: %s" % result)
        return 0 if result == "ok" else 1
    if command == "show":
        require_zones(args, zones, unreadable)
        found = records.ordered(r for r in zones[args[0]] if not types or r.type in types)
        for line in show.render(args[0], found, options.get("--format", "zone")):
            print(line)
        return 0
    operations = changes.parse(store.read_text(args[0]), zones)
    return applying.apply(zones, operations, "--dry-run" in options)


def main():
    sys.stdout.reconfigure(encoding="latin-1", errors="replace")
    try:
        return run(sys.argv[1:])
    except UsageError as error:
        print("zonebook: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
