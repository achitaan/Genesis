"""Check, tabulate and simulate digital circuits: the command line."""
import sys

import commands

# command: function, number of files, options with their allowed values
COMMANDS = {
    "check": (commands.check, 1, {"--top": None}),
    "table": (commands.table, 1, {"--top": None, "--format": ("text", "csv")}),
    "run": (commands.run, 2, {"--top": None, "--out": None,
                              "--format": ("text", "csv", "vcd")}),
}
DEFAULTS = {"--top": None, "--format": "text", "--out": None}


def parse_arguments(argv):
    if not argv or argv[0] not in COMMANDS:
        raise commands.UsageError("unknown command")
    function, file_count, allowed = COMMANDS[argv[0]]
    options = dict(DEFAULTS)
    files = []
    rest = iter(argv[1:])
    for arg in rest:
        if not arg.startswith("-"):
            files.append(arg)
            continue
        value = next(rest, "-")
        if arg not in allowed or value.startswith("-"):
            raise commands.UsageError(f"bad option {arg}")
        choices = allowed[arg]
        if choices is not None and value not in choices:
            raise commands.UsageError(f"bad value for {arg}")
        options[arg] = value
    if len(files) != file_count:
        raise commands.UsageError("wrong number of files")
    return function, files, options


def main(argv):
    try:
        function, files, options = parse_arguments(argv)
        return function(files, options)
    except commands.UsageError as error:
        print(error, file=sys.stderr)
        return 2
    except commands.DesignError as error:
        print(error)
        return 3
    except commands.ScriptError as error:
        print(error)
        return 4


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
