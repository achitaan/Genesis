"""Zonebook - look after the name server zones of a small network (see zonebook.txt)."""
import sys

from changes import apply_changes, parse_changes
from check import check_zones
from errors import InputError, SyntaxFault
from lookup import Resolver
from names import parse_name
from records import parse_type
from show import FORMATS, show_lines
from zones import ENCODING, load_zones, read_text


def parse_arguments(arguments, flags=(), valued=(), repeatable=()):
    """(other arguments, options); options has True for flags, lists of values for the others."""
    words, options = [], {}
    rest = iter(arguments)
    for argument in rest:
        if not argument.startswith("--"):
            words.append(argument)
            continue
        if argument in options and argument not in repeatable:
            raise InputError(f"{argument} is given twice")
        if argument in flags:
            options[argument] = True
        elif argument in valued:
            value = next(rest, None)
            if value is None:
                raise InputError(f"{argument} needs a value")
            options.setdefault(argument, []).append(value)
        else:
            raise InputError(f"unknown option {argument}")
    return words, options


def expect_words(words, least, most):
    if not least <= len(words) <= most:
        raise InputError("missing or extra arguments")


def load_readable_zones():
    zones, unreadable = load_zones()
    for name, line in unreadable.items():
        raise InputError(f"zone {name} is unreadable at line {line}")
    return zones


# Every command takes its arguments and returns the exit status and the output lines.

def run_check(arguments):
    words, _ = parse_arguments(arguments)
    zones, unreadable = load_zones()
    known = zones.keys() | unreadable.keys()
    for name in words:
        if name not in known:
            raise InputError(f"there is no zone {name}")
    findings = check_zones(zones, unreadable, set(words) or known)
    errors = sum(finding.is_error for finding in findings)
    summary = f"{errors} errors, {len(findings) - errors} warnings"
    return (1 if errors else 0), [str(finding) for finding in findings] + [summary]


def run_lookup(arguments):
    words, _ = parse_arguments(arguments)
    expect_words(words, 1, 2)
    if words[0] == "@":
        raise InputError("the name is not complete")
    name = parse_name(words[0].removesuffix(".") + ".", "")
    record_type = parse_type(words[1]) if len(words) == 2 else "A"
    result, records = Resolver(load_readable_zones()).lookup(name, record_type)
    return (0 if result == "ok" else 1), [str(record) for record in records] + [f"result: {result}"]


def run_show(arguments):
    words, options = parse_arguments(arguments, valued=("--type", "--format"),
                                     repeatable=("--type",))
    expect_words(words, 1, 1)
    types = {parse_type(text) for text in options.get("--type", [])}
    layout = options.get("--format", ["zone"])[0]
    if layout not in FORMATS:
        raise InputError(f"unknown format {layout}")
    zones = load_readable_zones()
    if words[0] not in zones:
        raise InputError(f"there is no zone {words[0]}")
    return 0, show_lines(zones[words[0]], types, layout)


def run_apply(arguments):
    words, options = parse_arguments(arguments, flags=("--dry-run",))
    expect_words(words, 1, 1)
    zones = load_readable_zones()
    operations = parse_changes(read_text(words[0]), zones)
    return apply_changes(operations, zones, "--dry-run" in options)


COMMANDS = {"check": run_check, "lookup": run_lookup, "show": run_show, "apply": run_apply}


def main():
    sys.set_int_max_str_digits(0)       # numbers of any length are just too great, not a failure
    try:
        if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
            raise InputError("the commands are check, lookup, show and apply")
        status, lines = COMMANDS[sys.argv[1]](sys.argv[2:])
    except (InputError, SyntaxFault, OSError) as error:
        print(f"zonebook: {error}", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(**ENCODING)
    sys.stdout.write("".join(line + "\n" for line in lines))
    return status


if __name__ == "__main__":
    sys.exit(main())
