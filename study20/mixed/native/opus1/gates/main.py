"""Checks, tabulates and simulates digital circuits (see gates.txt)."""
import sys

from circuit import Circuit
from design import INPUT, OUTPUT, Module
from errors import DesignError, ScriptError, UsageError
from formats import record_lines, table_lines
from options import CHECK, TABLE, Options, parse_options
from parser import parse_design
from rules import check_rules
from script import parse_script
from simulate import make_table, ports, run_script
from structure import bits_of, check_loops, count_all

MAX_TABLE_BITS = 12


def read_file(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except (OSError, ValueError):
        raise UsageError("cannot read " + path)


def print_lines(lines: list[str]) -> None:
    sys.stdout.write("\n".join(lines) + "\n")


def write_file(path: str, lines: list[str]) -> None:
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    except OSError:
        raise UsageError("cannot write " + path)


def count_line(title: str, number: int, bits: int) -> str:
    return title + " " + str(number) + ", bits " + str(bits)


def check_command(top: Module, by_name: dict[str, Module]) -> int:
    inputs = top.of_kind(INPUT)
    outputs = top.of_kind(OUTPUT)
    counts = count_all(top, by_name)
    lines = ["module " + top.name,
             count_line("inputs", len(inputs), bits_of(inputs)),
             count_line("outputs", len(outputs), bits_of(outputs)),
             count_line("registers", counts.registers, counts.register_bits),
             "instances " + str(counts.instances)]
    for name in sorted(counts.uses.keys()):
        lines.append("uses " + name + " " + str(counts.uses[name]))
    print_lines(lines)
    return 0


def table_command(options: Options, top: Module, by_name: dict[str, Module]) -> int:
    counts = count_all(top, by_name)
    if counts.registers > 0 or bits_of(top.of_kind(INPUT)) > MAX_TABLE_BITS:
        raise UsageError("no table for " + top.name)
    names = [s.name for s in ports(top)]
    rows = make_table(Circuit(top, by_name), top)
    print_lines(table_lines(names, rows, options.style))
    return 0


def run_command(options: Options, script_text: str, top: Module,
                by_name: dict[str, Module]) -> int:
    circuit = Circuit(top, by_name)
    script = parse_script(script_text, circuit, [s.name for s in top.of_kind(INPUT)])
    result = run_script(circuit, script, top)
    lines = record_lines(result.record, options.style, top.name)
    if options.out != "":
        write_file(options.out, lines)
        lines = []
    failed = len(result.failures)
    lines.extend(result.failures)
    lines.append("cycles " + str(len(result.record.rows)) + ", checks " + str(result.checks)
                 + ", failed " + str(failed))
    print_lines(lines)
    return 1 if failed > 0 else 0


def run_program(args: list[str]) -> int:
    options = parse_options(args)
    texts = [read_file(path) for path in options.files]

    modules = parse_design(texts[0])
    by_name = check_rules(modules)
    top = modules[len(modules) - 1]
    if options.has_top:
        if options.top not in by_name:
            raise UsageError("no module " + options.top)
        top = by_name[options.top]
    check_loops(top, by_name)

    if options.command == CHECK:
        return check_command(top, by_name)
    if options.command == TABLE:
        return table_command(options, top, by_name)
    return run_command(options, texts[1], top, by_name)


def main() -> int:
    try:
        return run_program(sys.argv[1:])
    except UsageError as error:
        sys.stderr.write("gates: " + str(error) + "\n")
        return 2
    except DesignError as error:
        print("design error " + str(error) if str(error) != "loop" else "design error: loop")
        return 3
    except ScriptError as error:
        print("script error in line " + str(error))
        return 4


if __name__ == "__main__":
    sys.exit(main())
