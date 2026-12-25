"""The command line."""
import sys

import changes
import names
import records
import store
from apply import Refusal, apply
from check import findings
from errors import InputError, Invalid
from lookup import Server
from show import FORMATS, render


def split_arguments(args, valued=(), flags=()):
    """(positional arguments, option -> list of values)."""
    positional, options = [], {}
    rest = iter(args)
    for arg in rest:
        if not arg.startswith("--"):
            positional.append(arg)
            continue
        value = True
        if arg in valued:
            value = next(rest, None)
            if value is None:
                raise InputError("missing value for %s" % arg)
        elif arg not in flags:
            raise InputError("unknown option %s" % arg)
        if arg in options and arg != "--type":
            raise InputError("option %s given twice" % arg)
        options.setdefault(arg, []).append(value)
    return positional, options


def require_count(positional, low, high=None):
    if len(positional) < low or (high is not None and len(positional) > high):
        raise InputError("missing or extra arguments")


def require_zone(zone, known):
    if zone not in known:
        raise InputError("no zone %s" % zone)


def command_check(args):
    wanted, _ = split_arguments(args)
    zones, unreadable = store.load_all()
    for zone in wanted:
        require_zone(zone, {*zones, *unreadable})
    lines = findings(zones, unreadable)
    if wanted:
        lines = [line for line in lines if line.split(": ")[0] in wanted]
    errors = sum(1 for line in lines if line.split(": ")[1] == "error")
    for line in lines:
        print(line)
    print("%d errors, %d warnings" % (errors, len(lines) - errors))
    return 1 if errors else 0


def command_lookup(args):
    positional, _ = split_arguments(args)
    require_count(positional, 1, 2)
    name = positional[0]
    try:
        name = names.valid_name(name if name.endswith(".") else name + ".")
        rtype = records.parse_type(positional[1] if len(positional) > 1 else "A")
    except Invalid:
        raise InputError("bad NAME or TYPE")
    output, result = Server(store.load_readable()).lookup(name, rtype, records.order)
    for record in output:
        print(record)
    print("result: %s" % result)
    return 0 if result == "ok" else 1


def command_show(args):
    positional, options = split_arguments(args, valued=("--type", "--format"))
    require_count(positional, 1, 1)
    form = options.get("--format", ["zone"])[0]
    if form not in FORMATS:
        raise InputError("bad format")
    try:
        types = {records.parse_type(t) for t in options.get("--type", [])}
    except Invalid:
        raise InputError("bad type")
    zones = store.load_readable()
    zone = positional[0]
    require_zone(zone, zones)
    for line in render(zone, zones[zone], types, form):
        print(line)
    return 0


def command_apply(args):
    positional, options = split_arguments(args, flags=("--dry-run",))
    require_count(positional, 1, 1)
    zones = store.load_readable()
    try:
        content = store.read_text(positional[0])
    except (OSError, ValueError) as error:
        raise InputError(str(error))
    operations = changes.parse(content, zones)
    try:
        output = apply(zones, operations, "--dry-run" in options)
    except Refusal as refusal:
        for line in refusal.lines:
            print(line)
        return 1
    for line in output:
        print(line)
    return 0


COMMANDS = {"check": command_check, "lookup": command_lookup,
            "show": command_show, "apply": command_apply}


def main(argv):
    try:
        if not argv or argv[0] not in COMMANDS:
            raise InputError("unknown or missing command")
        return COMMANDS[argv[0]](argv[1:])
    except InputError as error:
        print("zonebook: %s" % error, file=sys.stderr)
        return 2
