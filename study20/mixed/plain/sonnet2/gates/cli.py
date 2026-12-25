"""Command line handling and the three commands."""
import os
import sys

import check
import loops
import netlist
import output
import parser
import rules
import script
import table
from errors import Failure, UsageError

# command -> (number of files, options with their permitted values)
COMMANDS = {
    "check": (1, {"--top": None}),
    "table": (1, {"--top": None, "--format": ("text", "csv")}),
    "run": (2, {"--top": None, "--format": ("text", "csv", "vcd"),
                "--out": None}),
}


def parse_args(argv):
    if not argv or argv[0] not in COMMANDS:
        raise UsageError("unknown or missing command")
    command = argv[0]
    count, allowed = COMMANDS[command]
    options, files = {}, []
    rest = iter(argv[1:])
    for arg in rest:
        if not arg.startswith("-"):
            files.append(arg)
            continue
        value = next(rest, None)
        if arg not in allowed or value is None or value.startswith("-"):
            raise UsageError("bad option " + arg)
        options[arg] = value
    for name, value in options.items():
        if allowed[name] and value not in allowed[name]:
            raise UsageError("impossible value for " + name)
    if len(files) != count:
        raise UsageError("wrong number of files")
    out = options.get("--out")
    if out is not None and (not out or os.path.isdir(out)
                            or not os.path.isdir(os.path.dirname(out) or ".")):
        raise UsageError("cannot write " + out)
    return command, files, options


def read(path):
    try:
        with open(path, "rb") as handle:
            return handle.read().decode("latin-1")
    except OSError as error:
        raise UsageError(str(error))


def load_design(text, top):
    """Parse and verify a design; return (modules by name, chosen module)."""
    modules = parser.parse_design(text)
    by_name = rules.verify(modules)
    if top is None:
        chosen = modules[-1]
    elif top in by_name:
        chosen = by_name[top]
    else:
        raise UsageError("no module " + top)
    loops.verify(chosen, by_name)
    return by_name, chosen


def execute(command, files, options):
    texts = [read(path) for path in files]
    by_name, chosen = load_design(texts[0], options.get("--top"))
    fmt = options.get("--format", "text")
    if command == "check":
        sys.stdout.write(check.report(chosen, by_name))
        return 0
    if command == "table":
        if not table.possible(chosen, by_name):
            raise UsageError("module has no table")
        sys.stdout.write(table.render(netlist.build(chosen, by_name), fmt))
        return 0
    circuit = netlist.build(chosen, by_name)
    steps = script.parse(texts[1], circuit)
    result = script.execute(steps, circuit)
    record = output.record(fmt, chosen.name, result)
    out = options.get("--out")
    if out is None:
        sys.stdout.write(record)
    else:
        try:
            with open(out, "w", encoding="ascii", newline="\n") as handle:
                handle.write(record)
        except OSError as error:
            raise UsageError(str(error))
    sys.stdout.write(result.summary())
    return 1 if result.failures else 0


def run(argv):
    try:
        return execute(*parse_args(argv))
    except Failure as failure:
        if failure.message:
            print(failure.message)
        else:
            print("gates: %s" % failure, file=sys.stderr)
        return failure.status
