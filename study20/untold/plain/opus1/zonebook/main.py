"""ZONEBOOK - look after the name server zones of a small network.

  check [ZONE ...]
  lookup NAME [TYPE]
  show ZONE [--type TYPE]... [--format zone|csv|json]
  apply CHANGES [--dry-run]
"""

import sys
from collections import namedtuple

import commands
from errors import InputError

# keyword: the parameter of the command; kind: flag, value or list (repeatable).
Option = namedtuple("Option", "keyword kind")

# most is None if any number of arguments is allowed.
Command = namedtuple("Command", "function least most options")

COMMANDS = {
    "check": Command(commands.check, 0, None, {}),
    "lookup": Command(commands.lookup, 1, 2, {}),
    "show": Command(commands.show, 1, 1, {"--type": Option("types", "list"),
                                          "--format": Option("layout", "value")}),
    "apply": Command(commands.apply, 1, 1, {"--dry-run": Option("dry_run", "flag")}),
}


def parse_arguments(command, words):
    """Returns (arguments, {keyword: value}) for the function of the command."""
    arguments, options = [], {}
    rest = iter(words)
    for word in rest:
        if not word.startswith("--"):
            arguments.append(word)
            continue
        if word not in command.options:
            raise InputError("unknown option " + word)
        keyword, kind = command.options[word]
        if keyword in options and kind != "list":
            raise InputError("option given twice: " + word)
        value = True if kind == "flag" else next(rest, None)
        if value is None:
            raise InputError("no value for " + word)
        if kind == "list":
            options.setdefault(keyword, []).append(value)
        else:
            options[keyword] = value
    if len(arguments) < command.least or (command.most is not None
                                          and len(arguments) > command.most):
        raise InputError("wrong number of arguments")
    return arguments, options


def main(words):
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    try:
        if not words or words[0] not in COMMANDS:
            raise InputError("unknown or missing command")
        command = COMMANDS[words[0]]
        arguments, options = parse_arguments(command, words[1:])
        return command.function(*arguments, **options)
    except InputError as error:
        print("zonebook: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
