"""The command line: options, files, the three commands and the exit status."""

import os
import sys
from dataclasses import dataclass, field

import report
from analysis import check_loops, count
from circuit import Circuit
from errors import DesignError, ScriptError, UsageError
from parser import parse_design
from rules import check_rules
from script import parse_script
from simulate import run_script, table_rows

MAX_TABLE_BITS = 12

FILES = {"check": 1, "table": 1, "run": 2}
OPTIONS = {"check": {"--top"}, "table": {"--top", "--format"},
           "run": {"--top", "--format", "--out"}}
FORMATS = {"table": {"text", "csv"}, "run": {"text", "csv", "vcd"}}


@dataclass
class Arguments:
    command: str
    files: list = field(default_factory=list)
    options: dict = field(default_factory=dict)


def main(args):
    sys.setrecursionlimit(1000000)  # expressions may be nested deeply
    sys.set_int_max_str_digits(0)
    try:
        status, lines = execute(parse_arguments(args))
    except UsageError as error:
        print("gates: %s" % error, file=sys.stderr)
        return 2
    except DesignError as error:
        status = 3
        lines = ["design error: loop" if error.line is None
                 else "design error in line %d" % error.line]
    except ScriptError as error:
        status = 4
        lines = ["script error in line %d" % error.line]
    sys.stdout.write(join(lines))
    return status


def parse_arguments(args):
    if not args or args[0] not in FILES:
        raise UsageError("the first argument must be check, table or run")
    arguments = Arguments(args[0])
    rest = iter(args[1:])
    for arg in rest:
        if not arg.startswith("-"):
            arguments.files.append(arg)
            continue
        if arg not in OPTIONS[arguments.command]:
            raise UsageError("unknown option " + arg)
        value = next(rest, "-")
        if value.startswith("-") or not value:
            raise UsageError("no value for " + arg)
        if arg == "--format" and value not in FORMATS[arguments.command]:
            raise UsageError("unknown format " + value)
        arguments.options[arg] = value
    if len(arguments.files) != FILES[arguments.command]:
        raise UsageError("wrong number of files")
    out = arguments.options.get("--out")
    if out is not None and (os.path.isdir(out) or not os.path.isdir(os.path.dirname(out) or ".")):
        raise UsageError("cannot write " + out)
    return arguments


def read_lines(name):
    try:
        with open(name, encoding="utf-8", errors="surrogateescape", newline="") as file:
            return file.read().replace("\r\n", "\n").split("\n")
    except (OSError, ValueError) as error:
        raise UsageError(str(error)) from None


def execute(arguments):
    """Run the command; return the exit status and the lines for stdout."""
    contents = [read_lines(name) for name in arguments.files]
    form = arguments.options.get("--format", "text")
    module = load_module(contents[0], arguments.options.get("--top"))
    if arguments.command == "check":
        return 0, report.check_report(module)
    if arguments.command == "table":
        if (count(module).registers
                or sum(signal.width for signal in module.inputs) > MAX_TABLE_BITS):
            raise UsageError("no table for module " + module.name)
        headings = [signal.name for signal in module.inputs + module.outputs]
        return 0, report.table(form, headings, table_rows(Circuit(module)))
    script = parse_script(contents[1], module)
    run = run_script(Circuit(module), script)
    lines = report.record(form, module, run)
    if "--out" in arguments.options:
        write_file(arguments.options["--out"], lines)
        lines = []
    return 1 if run.failures else 0, lines + report.summary(run)


def load_module(lines, top):
    """Return the chosen module of a design after all checks."""
    modules = parse_design(lines)
    check_rules(modules)
    if top is None:
        module = modules[-1]
    else:
        module = next((module for module in modules if module.name == top), None)
        if module is None:
            raise UsageError("no module " + top)
    check_loops(module)
    return module


def join(lines):
    return "".join(line + "\n" for line in lines)


def write_file(name, lines):
    try:
        with open(name, "w", encoding="utf-8", newline="\n") as file:
            file.write(join(lines))
    except OSError as error:
        raise UsageError(str(error)) from None
