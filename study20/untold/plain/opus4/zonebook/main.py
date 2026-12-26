"""Look after the name server zones of a small network: start of the program."""
import sys

import commands
from errors import InputError

FLAG, SINGLE, REPEATED = "flag", "single", "repeated"

# command: (least and most number of arguments, its options)
FORMS = {
    "check": (0, None, {}),
    "lookup": (1, 2, {}),
    "show": (1, 1, {"--type": REPEATED, "--format": SINGLE}),
    "apply": (1, 1, {"--dry-run": FLAG}),
}


def split_arguments(args):
    """Returns command, arguments and options; raises InputError."""
    if not args or args[0] not in FORMS:
        raise InputError()
    least, most, known = FORMS[args[0]]
    positional, options = [], {}
    rest = iter(args[1:])
    for arg in rest:
        if not arg.startswith("--"):
            positional.append(arg)
            continue
        kind = known.get(arg)
        if kind is None or (arg in options and kind != REPEATED):
            raise InputError()
        value = True if kind == FLAG else next(rest, None)
        if value is None:
            raise InputError()
        if kind == REPEATED:
            options.setdefault(arg, []).append(value)
        else:
            options[arg] = value
    if len(positional) < least or (most is not None and len(positional) > most):
        raise InputError()
    return args[0], positional, options


def run(args):
    command, positional, options = split_arguments(args)
    if command == "check":
        return commands.check(positional)
    if command == "lookup":
        return commands.lookup(*positional)
    if command == "show":
        return commands.show(positional[0], options.get("--type", []),
                             options.get("--format", "zone"))
    return commands.apply(positional[0], "--dry-run" in options)


def main(args):
    try:
        lines, status = run(args)
    except InputError:
        return 2
    for line in lines:
        print(line)
    return status


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    sys.set_int_max_str_digits(0)  # numbers may have any length
    sys.exit(main(sys.argv[1:]))
