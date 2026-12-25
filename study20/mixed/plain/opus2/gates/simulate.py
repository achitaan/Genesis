"""Runs a circuit: truth tables and scripts."""

from dataclasses import dataclass

from script import Expect, Set, Step


@dataclass
class Failure:
    line: int
    cycle: int
    signal: str
    value: int
    expected: int


@dataclass
class Run:
    names: list     # of the watched signals
    widths: list
    rows: list      # per cycle a tuple of their values
    checks: int
    failures: list


def table_rows(circuit):
    """The values of inputs and outputs for each combination of inputs, counting up."""
    settle = circuit.compile_settle(circuit.inputs + circuit.outputs)
    values = circuit.start_values()
    rows = []
    for combination in range(1 << sum(circuit.widths[slot] for slot in circuit.inputs)):
        rest = combination
        for slot in reversed(circuit.inputs):
            width = circuit.widths[slot]
            values[slot] = rest & ((1 << width) - 1)
            rest >>= width
        rows.append(settle(values))
    return rows


def run_script(circuit, script):
    paths = script.watched or [(signal.name,) for signal in
                               circuit.top.inputs + circuit.top.outputs]
    slots = [circuit.slots[path] for path in paths]
    run = Run([".".join(path) for path in paths], [circuit.widths[slot] for slot in slots],
              [], 0, [])
    values = circuit.start_values()
    clock = circuit.compile_clock(slots)
    compared = list(dict.fromkeys(
        circuit.slots[path] for action in script.actions if isinstance(action, Expect)
        for path, _ in action.comparisons))
    settle = circuit.compile_settle(compared)
    for action in script.actions:
        if isinstance(action, Set):
            for name, value in action.values.items():
                values[circuit.slots[(name,)]] = value
        elif isinstance(action, Step):
            clock(values, action.cycles, run.rows.append)
        else:
            present = dict(zip(compared, settle(values)))
            compare(circuit, action, present, run)
    return run


def compare(circuit, action, present, run):
    for path, expected in action.comparisons:
        value = present[circuit.slots[path]]
        run.checks += 1
        if value != expected:
            run.failures.append(
                Failure(action.line, len(run.rows), ".".join(path), value, expected))
