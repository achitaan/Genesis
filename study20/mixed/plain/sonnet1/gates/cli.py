"""The command line and the three commands."""

import os
import sys

import formats
from analysis import summarize
from checker import check_design
from circuit import Circuit
from errors import GatesError, UsageError
from parser import parse_design
from script import parse_script
from simulator import run_script, truth_table

# command -> (number of files, {option: allowed values or None for any})
COMMANDS = {
    "check": (1, {"--top": None}),
    "table": (1, {"--top": None, "--format": ("text", "csv")}),
    "run": (2, {"--top": None, "--format": ("text", "csv", "vcd"),
                "--out": None}),
}


def parse_arguments(argv):
    if not argv or argv[0] not in COMMANDS:
        raise UsageError("expected the command check, table or run")
    command = argv[0]
    file_count, allowed = COMMANDS[command]
    options, files = {}, []
    rest = iter(argv[1:])
    for argument in rest:
        if not argument.startswith("-"):
            files.append(argument)
            continue
        if argument not in allowed:
            raise UsageError("unknown option %s" % argument)
        value = next(rest, None)
        if value is None or value.startswith("-"):
            raise UsageError("%s needs a value" % argument)
        options[argument] = value
    for option, value in options.items():
        if allowed[option] and value not in allowed[option]:
            raise UsageError("bad value for %s" % option)
    if len(files) != file_count:
        raise UsageError("wrong number of files")
    return command, files, options


def read_file(path):
    try:
        with open(path, "rb") as handle:
            return handle.read().decode("utf-8", "surrogateescape")
    except (OSError, ValueError) as error:
        raise UsageError("cannot read %s: %s" % (path, error))


def check_out(path):
    folder = os.path.dirname(path) or "."
    if not path or os.path.isdir(path) or not os.path.isdir(folder):
        raise UsageError("cannot write to %r" % path)


def write_file(path, text):
    try:
        with open(path, "w", encoding="ascii", newline="") as handle:
            handle.write(text)
    except (OSError, ValueError) as error:
        raise UsageError("cannot write %s: %s" % (path, error))


def check_report(module, summary):
    lines = ["module %s" % module.name]
    for kind in ("input", "output"):
        signals = module.signals(kind)
        lines.append("%ss %d, bits %d"
                     % (kind, len(signals), sum(s.width for s in signals)))
    lines.append("registers %d, bits %d"
                 % (summary.registers, summary.register_bits))
    lines.append("instances %d" % summary.instances)
    for name in sorted(summary.uses):
        lines.append("uses %s %d" % (name, summary.uses[name]))
    return "".join(line + "\n" for line in lines)


def execute(argv):
    command, files, options = parse_arguments(argv)
    texts = [read_file(path) for path in files]
    out = options.get("--out")
    if out is not None:
        check_out(out)

    modules = parse_design(texts[0])
    by_name = check_design(modules)
    top = options.get("--top")
    if top is None:
        module = modules[-1]
    elif top in by_name:
        module = by_name[top]
    else:
        raise UsageError("the design has no module %s" % top)
    summary = summarize(module, {})
    style = options.get("--format", "text")

    if command == "check":
        sys.stdout.write(check_report(module, summary))
        return 0

    if command == "table":
        inputs = module.signals("input")
        if summary.registers or sum(s.width for s in inputs) > 12:
            raise UsageError("module %s has no table" % module.name)
        headings = [s.name for s in inputs + module.signals("output")]
        sys.stdout.write(formats.table(
            headings, truth_table(Circuit(module)), style))
        return 0

    watched, statements = parse_script(texts[1], module)
    rows, failures, cycles, checks = run_script(
        Circuit(module), watched, statements)
    text = formats.record(style, module.name, watched, rows)
    if out is None:
        sys.stdout.write(text)
    else:
        write_file(out, text)
    for failure in failures:
        print(failure)
    print("cycles %d, checks %d, failed %d" % (cycles, checks, len(failures)))
    return 1 if failures else 0


def main(argv):
    try:
        return execute(argv)
    except UsageError as error:
        print("gates: %s" % error.message, file=sys.stderr)
        return error.status
    except GatesError as error:
        print(error.message)
        return error.status
