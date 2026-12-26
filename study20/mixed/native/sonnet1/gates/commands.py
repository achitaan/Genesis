"""What the three commands do once the design has been checked."""

from cli import Request
from errors import UsageError
from hierarchy import Summary
from model import Module
from netlist import Netlist, build_netlist
from report import record_lines, table_lines, vcd_lines
from script import parse_script
from simulate import run_script

MAX_TABLE_BITS = 12


def total_width(module: Module, kind: str) -> int:
    total = 0
    for signal in module.of_kind(kind):
        total += signal.width
    return total


def check(module: Module, summary: Summary) -> int:
    print("module " + module.name)
    for kind in ["input", "output"]:
        print(kind + "s " + str(len(module.of_kind(kind))) + ", bits "
              + str(total_width(module, kind)))
    print("registers " + str(summary.registers) + ", bits " + str(summary.register_bits))
    print("instances " + str(summary.instances))
    for name in sorted(summary.uses):
        print("uses " + name + " " + str(summary.uses[name]))
    return 0


def table(request: Request, module: Module, summary: Summary,
          modules: dict[str, Module]) -> int:
    bits = total_width(module, "input")
    if summary.registers > 0 or bits > MAX_TABLE_BITS:
        raise UsageError()
    net = build_netlist(module, modules)
    top = net.instances[0]
    inputs = module.of_kind("input")
    outputs = module.of_kind("output")
    rows: list[list[str]] = []
    for count in range(1 << bits):
        shift = bits
        for signal in inputs:
            shift -= signal.width
            net.values[top.signals[signal.name]] = (count >> shift) & ((1 << signal.width) - 1)
        net.settle()
        rows.append([str(net.values[top.signals[s.name]]) for s in inputs + outputs])
    header = [s.name for s in inputs + outputs]
    for line in table_lines(header, rows, request.style):
        print(line)
    return 0


def write_file(path: str, lines: list[str]) -> None:
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("".join([line + "\n" for line in lines]))
    except OSError:
        raise UsageError()


def run(request: Request, module: Module, modules: dict[str, Module],
        text: str) -> int:
    net = build_netlist(module, modules)
    script = parse_script(text, net)
    outcome = run_script(net, script)
    names = [w.text for w in script.watched]
    if request.style == "vcd":
        widths = [net.widths[w.index] for w in script.watched]
        lines = vcd_lines(module.name, names, widths, outcome.record)
    else:
        lines = record_lines(names, outcome.record, request.style)
    if request.has_out:
        write_file(request.out, lines)
    else:
        for line in lines:
            print(line)
    for failure in outcome.failures:
        print(failure)
    failed = len(outcome.failures)
    print("cycles " + str(outcome.cycles) + ", checks " + str(outcome.checks)
          + ", failed " + str(failed))
    return 1 if failed > 0 else 0
