"""Check, tabulate and simulate digital circuits."""
import sys

from circuit import Circuit
from commands import Run, check_lines, table_lines
from errors import DesignError, ScriptError, UsageError
from model import Design, Module
from options import Options, parse_options
from parsing import parse_design
from rules import check_rules
from script import parse_script
from structure import check_loops


def read_file(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as file:
            return file.read()
    except (OSError, ValueError):
        raise UsageError("cannot read " + path)


def write_file(path: str, lines: list[str]) -> None:
    try:
        with open(path, "w", encoding="utf-8") as file:
            file.write("\n".join(lines) + "\n")
    except OSError:
        raise UsageError("cannot write " + path)


def choose_module(design: Design, options: Options) -> Module:
    if not options.has_top:
        return design.modules[-1]
    if options.top not in design.by_name:
        raise UsageError("no module " + options.top)
    return design.by_name[options.top]


def execute(options: Options) -> int:
    design_text = read_file(options.files[0])
    script_text = ""
    if options.command == "run":
        script_text = read_file(options.files[1])
    design = parse_design(design_text)
    check_rules(design)
    top = choose_module(design, options)
    check_loops(design, top)
    if options.command == "check":
        print("\n".join(check_lines(design, top)))
        return 0
    if options.command == "table":
        print("\n".join(table_lines(design, top, options.form)))
        return 0
    circuit = Circuit(design, top)
    run = Run(circuit, parse_script(script_text, circuit))
    record = run.record_lines(options.form)
    if options.out != "":
        write_file(options.out, record)
    else:
        print("\n".join(record))
    print("\n".join(run.result_lines()))
    return 1 if len(run.failures) > 0 else 0


def main() -> int:
    try:
        return execute(parse_options(sys.argv[1:]))
    except UsageError as error:
        print("gates: " + str(error), file=sys.stderr)
        return 2
    except DesignError as error:
        if error.line == 0:
            print("design error: loop")
        else:
            print(f"design error in line {error.line}")
        return 3
    except ScriptError as error:
        print(f"script error in line {error.line}")
        return 4


if __name__ == "__main__":
    sys.exit(main())
