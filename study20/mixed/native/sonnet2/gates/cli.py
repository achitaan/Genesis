"""The command line and the three commands."""
import os
import sys

from circuit import Circuit
from errors import usage_error
from report import check_lines, record_table, table_lines, truth_table, vcd_lines
from rules import check_design
from script import parse_script
from simulate import run_script
from syntax import parse_design

OPTIONS = {
    "check": ("--top",),
    "table": ("--top", "--format"),
    "run": ("--top", "--format", "--out"),
}
FORMATS = {"check": ("text",), "table": ("text", "csv"), "run": ("text", "csv", "vcd")}


class Arguments:
    def __init__(self):
        self.command = ""
        self.files = []
        self.options = {}


def parse_arguments(words):
    arguments = Arguments()
    if len(words) == 0 or words[0] not in OPTIONS:
        usage_error("expected check, table or run")
    arguments.command = words[0]
    i = 1
    while i < len(words):
        word = words[i]
        if word.startswith("-"):
            if word not in OPTIONS[arguments.command]:
                usage_error("unknown option " + word)
            if i + 1 >= len(words) or words[i + 1].startswith("-"):
                usage_error("missing value for " + word)
            arguments.options[word] = words[i + 1]
            i += 2
        else:
            arguments.files.append(word)
            i += 1
    wanted = 2 if arguments.command == "run" else 1
    if len(arguments.files) != wanted:
        usage_error("wrong number of files")
    if arguments.options.get("--format", "text") not in FORMATS[arguments.command]:
        usage_error("impossible format")
    return arguments


def read_file(path):
    text = ""
    try:
        with open(path, "rb") as handle:
            text = handle.read().decode("latin-1")
    except OSError:
        usage_error("cannot read " + path)
    return text


def check_out(path):
    folder = os.path.dirname(path)
    if folder == "":
        folder = "."
    if path == "" or os.path.isdir(path) or not os.path.isdir(folder):
        usage_error("cannot write " + path)


def write_file(path, lines):
    try:
        with open(path, "wb") as handle:
            handle.write("".join([line + "\n" for line in lines]).encode("utf-8"))
    except OSError:
        usage_error("cannot write " + path)


def print_lines(lines):
    for line in lines:
        print(line)


def choose_module(modules, modules_by_name, options):
    if "--top" not in options:
        return modules[-1]
    name = options["--top"]
    if name not in modules_by_name:
        usage_error("no module " + name)
    return modules_by_name[name]


def run_command(arguments, module, circuit, script_text):
    script = parse_script(script_text, circuit)
    trace = run_script(circuit, script)
    style = arguments.options.get("--format", "text")
    if style == "vcd":
        record = vcd_lines(module, circuit, script, trace)
    else:
        record = record_table(script, trace, style)
    if "--out" in arguments.options:
        write_file(arguments.options["--out"], record)
    else:
        print_lines(record)
    print_lines(trace.failures)
    failed = len(trace.failures)
    print("cycles %d, checks %d, failed %d" % (trace.cycles, trace.checks, failed))
    if failed > 0:
        sys.exit(1)


def main():
    arguments = parse_arguments(sys.argv[1:])
    design_text = read_file(arguments.files[0])
    script_text = ""
    if arguments.command == "run":
        script_text = read_file(arguments.files[1])
    if "--out" in arguments.options:
        check_out(arguments.options["--out"])
    modules = parse_design(design_text)
    modules_by_name = check_design(modules)
    module = choose_module(modules, modules_by_name, arguments.options)
    circuit = Circuit(module)
    if arguments.command == "check":
        print_lines(check_lines(module, circuit))
    elif arguments.command == "table":
        bits = sum([signal.width for signal in module.inputs()])
        if len(circuit.registers) > 0 or bits > 12:
            usage_error("no table for module " + module.name)
        header, rows = truth_table(module, circuit)
        print_lines(table_lines(header, rows, arguments.options.get("--format", "text")))
    else:
        run_command(arguments, module, circuit, script_text)
