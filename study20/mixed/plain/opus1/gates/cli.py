"""The command line."""
import os
from types import SimpleNamespace

from errors import UsageError

# command: (its files, its options with the values allowed; None: any)
COMMANDS = {
    "check": (("design",), {"top": None}),
    "table": (("design",), {"top": None, "format": ("text", "csv")}),
    "run": (("design", "script"),
            {"top": None, "format": ("text", "csv", "vcd"), "out": None}),
}


def read_file(path):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as file:
            return file.read()
    except (OSError, ValueError) as error:
        raise UsageError(str(error))


def check_out(path):
    if not path or os.path.isdir(path):
        raise UsageError(f"--out: cannot write to '{path}'")
    if not os.path.isdir(os.path.dirname(path) or "."):
        raise UsageError(f"--out: no folder for '{path}'")


def parse_arguments(args):
    """Return the command, the options, and the text of the files."""
    if not args or args[0] not in COMMANDS:
        raise UsageError("expected a command: " + ", ".join(COMMANDS))
    file_names, allowed = COMMANDS[args[0]]
    options = SimpleNamespace(command=args[0], top=None, format="text", out=None)
    paths = []
    rest = iter(args[1:])
    for arg in rest:
        if not arg.startswith("-"):
            paths.append(arg)
            continue
        name = arg[2:]
        if not arg.startswith("--") or name not in allowed:
            raise UsageError(f"unknown option {arg}")
        value = next(rest, None)
        if value is None or value.startswith("-"):
            raise UsageError(f"{arg} needs a value")
        if allowed[name] and value not in allowed[name]:
            raise UsageError(f"{arg}: impossible value {value}")
        setattr(options, name, value)
    if len(paths) != len(file_names):
        raise UsageError("wrong number of files")
    for name, path in zip(file_names, paths):
        setattr(options, name, read_file(path))
    if options.out is not None:
        check_out(options.out)
    return options
