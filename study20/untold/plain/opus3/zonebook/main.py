"""Look after the name server zones of a small network: python3 zonebook/main.py COMMAND ..."""

import sys

sys.dont_write_bytecode = True      # leave no files behind, wherever the program is started
sys.set_int_max_str_digits(0)       # numbers of any length can be compared with their limits

from changes import Refused, ZoneChange, carry_out, parse_changes
from check import ERROR, WARNING, check_zone, unreadable_finding
from lookup import OK, look_up
from records import parse_name, parse_type
from show import FORMATS
from store import append_history, read_text, read_zones, write_zone
from syntax import Malformed

SUCCESS = 0
NEGATIVE = 1
WRONG_INPUT = 2


class UsageError(Exception):
    """The command line does not have the right form."""


def split_arguments(arguments, valued=(), flags=()):
    """Return the arguments that are no options, and the list of values of each option."""
    positional = []
    options = {name: [] for name in (*valued, *flags)}
    rest = iter(arguments)
    for argument in rest:
        if not argument.startswith("--"):
            positional.append(argument)
        elif argument in flags:
            options[argument].append(True)
        elif argument in valued:
            value = next(rest, None)
            if value is None:
                raise UsageError(f"{argument} without value")
            options[argument].append(value)
        else:
            raise UsageError(f"unknown option {argument}")
    return positional, options


def require_count(arguments, least, most):
    if not least <= len(arguments) <= most:
        raise UsageError("wrong number of arguments")


def read_all_zones():
    """The zones for the commands that need all of them to be readable."""
    zones, unreadable = read_zones()
    if unreadable:
        raise UsageError("unreadable zone")
    return zones


def print_lines(lines):
    sys.stdout.write("".join(f"{line}\n" for line in lines))


def check_command(arguments):
    names, _ = split_arguments(arguments)
    zones, unreadable = read_zones()
    known = sorted([*zones, *unreadable])
    if not set(names) <= set(known):
        raise UsageError("no such zone")
    findings = []
    for name in known:
        if names and name not in names:
            continue
        if name in unreadable:
            findings.append(unreadable_finding(name, unreadable[name]))
        else:
            findings += check_zone(zones, zones[name])
    errors, warnings = (sum(finding.severity == severity for finding in findings)
                        for severity in (ERROR, WARNING))
    print_lines([*findings, f"{errors} errors, {warnings} warnings"])
    return NEGATIVE if errors else SUCCESS


def lookup_command(arguments):
    words, _ = split_arguments(arguments)
    require_count(words, 1, 2)
    name = parse_name(words[0])
    type_ = parse_type(words[1]) if len(words) == 2 else "A"
    result, records = look_up(read_all_zones(), name, type_)
    print_lines([*records, f"result: {result}"])
    return SUCCESS if result == OK else NEGATIVE


def show_command(arguments):
    names, options = split_arguments(arguments, valued=("--type", "--format"))
    require_count(names, 1, 1)
    types = {parse_type(value) for value in options["--type"]}
    formats = options["--format"] or ["zone"]
    if len(formats) > 1 or formats[0] not in FORMATS:
        raise UsageError("wrong format")
    zones = read_all_zones()
    if names[0] not in zones:
        raise UsageError("no such zone")
    records = [record for record in zones[names[0]].records()
               if not types or record.type in types]
    print_lines(FORMATS[formats[0]](names[0], records))
    return SUCCESS


def apply_command(arguments):
    files, options = split_arguments(arguments, flags=("--dry-run",))
    require_count(files, 1, 1)
    if len(options["--dry-run"]) > 1:
        raise UsageError("--dry-run is given twice")
    before = read_all_zones()
    steps = parse_changes(read_text(files[0]), before)
    try:
        after = carry_out(steps, before)
    except Refused as refusal:
        print_lines([refusal])
        return NEGATIVE

    changes = [change for name in sorted(before)
               if (change := ZoneChange(before[name], after[name]))]
    if not changes:
        print_lines(["nothing changed"])
        return SUCCESS
    errors = [finding for change in changes for finding in check_zone(after, change.after)
              if finding.severity == ERROR]
    if errors:
        print_lines([*errors, "refused"])
        return NEGATIVE

    output = []
    histories = []
    for change in changes:
        old_serial, new_serial = change.raise_serial()
        output += [f"{change.name} {old_serial} -> {new_serial}", *change.lines()]
        histories.append([f"change {old_serial} {new_serial}", *change.lines()])
    if not options["--dry-run"]:
        for change, history in zip(changes, histories):
            append_history(change.name, history)
            write_zone(change.after)
    print_lines(output)
    return SUCCESS


COMMANDS = {
    "check": check_command,
    "lookup": lookup_command,
    "show": show_command,
    "apply": apply_command,
}


def main(arguments):
    if not arguments or arguments[0] not in COMMANDS:
        return WRONG_INPUT
    try:
        return COMMANDS[arguments[0]](arguments[1:])
    except (UsageError, Malformed, OSError, ValueError):
        return WRONG_INPUT


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
