"""The commands check, table and run."""
import os

from circuit import Circuit, LoopError, Simulation
from design import check_design, read_design
from reports.summary import summary_lines
from reports.tables import FORMATS
from reports.vcd import vcd_lines
from script import Run, read_script
from tokens import Fault

MAX_TABLE_BITS = 12


class UsageError(Exception):
    """The command line is wrong, or a file cannot be used."""


class DesignError(Exception):
    pass


class ScriptError(Exception):
    pass


def load(name):
    try:
        with open(name, encoding="ascii") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError) as error:
        raise UsageError(error) from None


def build(text, top):
    """The circuit of the chosen module of a design text."""
    try:
        modules = read_design(text)
        check_design(modules)
    except Fault as fault:
        raise DesignError(f"design error in line {fault.line}") from None
    chosen = modules[-1]
    if top is not None:
        named = [module for module in modules if module.name == top]
        if not named:
            raise UsageError(f"no module {top}")
        chosen = named[0]
    try:
        return Circuit(chosen)
    except LoopError:
        raise DesignError("design error: loop") from None


def check(files, options):
    print("\n".join(summary_lines(build(load(files[0]), options["--top"]))))
    return 0


def table(files, options):
    circuit = build(load(files[0]), options["--top"])
    widths = [circuit.widths[slot] for slot in circuit.inputs]
    if circuit.registers or sum(widths) > MAX_TABLE_BITS:
        raise UsageError("this module has no truth table")
    simulation = Simulation(circuit)
    shown = circuit.inputs + circuit.outputs
    rows = []
    for number in range(1 << sum(widths)):
        for slot, width in zip(reversed(circuit.inputs), reversed(widths)):
            simulation.values[slot] = number & (1 << width) - 1
            number >>= width
        simulation.settle()
        rows.append([simulation.values[slot] for slot in shown])
    print("\n".join(FORMATS[options["--format"]](circuit.port_names(), rows)))
    return 0


def run(files, options):
    design_text, script_text = map(load, files)
    out = options["--out"]
    if out is not None and (os.path.isdir(out) or not os.path.isdir(os.path.dirname(out) or ".")):
        raise UsageError(f"cannot write {out}")
    circuit = build(design_text, options["--top"])
    try:
        script = read_script(script_text, circuit)
    except Fault as fault:
        raise ScriptError(f"script error in line {fault.line}") from None
    result = Run(circuit, script)
    lines = trace_lines(circuit, result, options)
    if out is not None:
        with open(out, "w", encoding="ascii") as handle:
            handle.write("\n".join(lines) + "\n")
        lines = []
    print("\n".join(lines + result.summary()))
    return 1 if result.failures else 0


def trace_lines(circuit, result, options):
    if options["--format"] == "vcd":
        return vcd_lines(circuit.module.name, result.paths, result.widths, result.rows)
    rows = [[cycle, *row] for cycle, row in enumerate(result.rows)]
    return FORMATS[options["--format"]](["cycle", *result.paths], rows)
