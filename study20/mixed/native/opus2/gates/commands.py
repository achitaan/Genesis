"""The work of the commands check, table and run. Each gives the lines to print."""
from circuit import Circuit
from errors import UsageError
from model import INPUT, OUTPUT, Design, Module, Signal
from record import Column, format_table, format_vcd
from script import EXPECT, SET, Script
from structure import count_all

MAX_TABLE_BITS = 12


def total_bits(signals: list[Signal]) -> int:
    return sum([signal.width for signal in signals])


def check_lines(design: Design, top: Module) -> list[str]:
    inputs = top.of_kind(INPUT)
    outputs = top.of_kind(OUTPUT)
    counts = count_all(design, top)
    lines = [f"module {top.name}",
             f"inputs {len(inputs)}, bits {total_bits(inputs)}",
             f"outputs {len(outputs)}, bits {total_bits(outputs)}",
             f"registers {counts.registers}, bits {counts.register_bits}",
             f"instances {sum(counts.uses.values())}"]
    for name in sorted(counts.uses):
        lines.append(f"uses {name} {counts.uses[name]}")
    return lines


def table_lines(design: Design, top: Module, form: str) -> list[str]:
    inputs = top.of_kind(INPUT)
    bits = total_bits(inputs)
    if count_all(design, top).registers > 0 or bits > MAX_TABLE_BITS:
        raise UsageError("this module has no table")
    circuit = Circuit(design, top)
    signals = inputs + top.of_kind(OUTPUT)
    columns = [Column(signal.name, signal.width) for signal in signals]
    cells = [circuit.cells[signal.name] for signal in signals]
    for count in range(1 << bits):
        rest = bits
        for signal in inputs:
            rest -= signal.width
            value = (count >> rest) & ((1 << signal.width) - 1)
            circuit.set_value(circuit.cells[signal.name], value)
        circuit.settle()
        for i in range(len(columns)):
            columns[i].values.append(circuit.values[cells[i]])
    return format_table(columns, form)


class Run:
    """The record and the comparisons of a script."""

    def __init__(self, circuit: Circuit, script: Script) -> None:
        self.circuit = circuit
        self.cycles = 0
        self.checks = 0
        self.failures: list[str] = []
        self.columns: list[Column] = []
        self.cells: list[int] = []
        watched = script.watched
        if len(watched) == 0:
            signals = circuit.top.of_kind(INPUT) + circuit.top.of_kind(OUTPUT)
            watched = [signal.name for signal in signals]
        for path in watched:
            cell = circuit.cells[path]
            self.cells.append(cell)
            self.columns.append(Column(path, circuit.widths[cell]))
        for action in script.actions:
            if action.kind == SET:
                circuit.set_value(action.cell, action.number)
            elif action.kind == EXPECT:
                self.compare(action.line, action.signal, action.cell, action.number)
            else:
                self.step(action.number)

    def compare(self, line: int, signal: str, cell: int, expected: int) -> None:
        self.circuit.settle()
        self.checks += 1
        value = self.circuit.values[cell]
        if value != expected:
            self.failures.append(
                f"line {line} cycle {self.cycles}: {signal} is {value}, expected {expected}")

    def step(self, count: int) -> None:
        for _ in range(count):
            self.circuit.settle()
            for i in range(len(self.cells)):
                self.columns[i].values.append(self.circuit.values[self.cells[i]])
            self.circuit.clock()
        self.cycles += count

    def record_lines(self, form: str) -> list[str]:
        if form == "vcd":
            return format_vcd(self.circuit.top.name, self.columns, self.cycles)
        cycle = Column("cycle", 0)
        cycle.values = list(range(self.cycles))
        return format_table([cycle] + self.columns, form)

    def result_lines(self) -> list[str]:
        summary = f"cycles {self.cycles}, checks {self.checks}, failed {len(self.failures)}"
        return self.failures + [summary]
