"""Check, tabulate and simulate digital circuits.

This file starts the program; the commands are put together here from
  cli.py       the command line
  lexer.py     symbols, names and numbers of a line
  design.py    the parts a design consists of
  parser.py    reads a design (errors of form)
  rules.py     checks names and widths (errors of rules)
  analysis.py  finds loops, counts registers and parts
  circuit.py   the circuit with all its parts, ready to be calculated
  script.py    reads and runs test scripts
  report.py    the forms of output
"""
import sys

sys.dont_write_bytecode = True      # leave no files behind

import analysis
import cli
import report
import script
from circuit import Circuit
from errors import DesignError, ScriptError, UsageError
from parser import parse_design
from rules import check_rules

MAX_TABLE_BITS = 12


def load_design(text, top):
    """Return the chosen module of a design that has been checked."""
    modules = parse_design(text)
    check_rules(modules)
    if top is None:
        chosen = modules[-1]
    else:
        chosen = next((m for m in modules if m.name == top), None)
        if chosen is None:
            raise UsageError(f"no module {top}")
    analysis.check_loops(chosen)
    return chosen


def check_command(module):
    return report.statistics(module, analysis.count(module)), 0


def table_command(module, layout):
    input_bits = sum(s.width for s in module.inputs)
    if analysis.count(module).registers or input_bits > MAX_TABLE_BITS:
        raise UsageError(f"module {module.name} has no table")
    headings = [s.name for s in module.inputs + module.outputs]
    rows = Circuit(module).truth_table()
    return report.RECORD_FORMATS[layout](headings, rows), 0


def run_command(module, options):
    circuit = Circuit(module)
    result = script.run(script.parse_script(options.script, circuit), circuit)
    if options.format == "vcd":
        widths = [circuit.signals[name].width for name in result.watched]
        record = report.vcd(module.name, result.watched, widths, result.rows)
    else:
        rows = [(cycle, *row) for cycle, row in enumerate(result.rows)]
        record = report.RECORD_FORMATS[options.format](
            ["cycle", *result.watched], rows)
    lines = report.comparisons(result)
    if options.out is None:
        lines = record + lines
    else:
        try:
            with open(options.out, "w", encoding="utf-8", newline="\n") as file:
                file.write("\n".join(record) + "\n")
        except OSError as error:
            raise UsageError(str(error))
    return lines, 1 if result.failures else 0


def run_program(args):
    options = cli.parse_arguments(args)
    module = load_design(options.design, options.top)
    if options.command == "check":
        return check_command(module)
    if options.command == "table":
        return table_command(module, options.format)
    return run_command(module, options)


def main():
    # Expressions may be nested deeply, and numbers may have many digits.
    sys.setrecursionlimit(1_000_000)
    sys.set_int_max_str_digits(0)
    try:
        lines, status = run_program(sys.argv[1:])
    except UsageError as error:
        print(error, file=sys.stderr)
        return 2
    except DesignError as error:
        lines, status = [f"design error{error}"], 3
    except ScriptError as error:
        lines, status = [f"script error{error}"], 4
    print("\n".join(lines))
    return status


if __name__ == "__main__":
    sys.exit(main())
