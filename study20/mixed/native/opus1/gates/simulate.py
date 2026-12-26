"""Runs a circuit: through a script, or through all combinations of its inputs."""
from circuit import Circuit
from design import INPUT, OUTPUT, Module, Signal
from script import SET, STEP, Script


class Record:
    """The values of the watched signals, one row for each cycle."""

    def __init__(self, names: list[str], widths: list[int]) -> None:
        self.names = names
        self.widths = widths
        self.rows: list[list[int]] = []


class RunResult:
    def __init__(self, record: Record) -> None:
        self.record = record
        self.failures: list[str] = []
        self.checks = 0


def ports(module: Module) -> list[Signal]:
    return module.of_kind(INPUT) + module.of_kind(OUTPUT)


def run_script(circuit: Circuit, script: Script, module: Module) -> RunResult:
    names = script.watched
    if len(names) == 0:
        names = [s.name for s in ports(module)]
    slots = [circuit.places[name].slot for name in names]
    result = RunResult(Record(names, [circuit.places[name].width for name in names]))
    rows = result.record.rows
    values = circuit.values
    settled = False
    for command in script.commands:
        if command.kind == SET:
            for target in command.targets:
                values[target.slot] = target.value
            settled = False
            continue
        if not settled:
            circuit.settle()
            settled = True
        if command.kind == STEP:
            for _ in range(command.cycles):
                if not settled:
                    circuit.settle()
                rows.append([values[slot] for slot in slots])
                settled = not circuit.clock()
            continue
        for target in command.targets:
            result.checks += 1
            value = values[target.slot]
            if value != target.value:
                result.failures.append(
                    "line " + str(command.line) + " cycle " + str(len(rows)) + ": " + target.path
                    + " is " + str(value) + ", expected " + str(target.value))
    return result


def make_table(circuit: Circuit, module: Module) -> list[list[int]]:
    """One row for each combination of inputs; the last input changes fastest."""
    slots = [circuit.places[s.name].slot for s in ports(module)]
    inputs = module.of_kind(INPUT)
    bits = 0
    for signal in inputs:
        bits += signal.width
    rows: list[list[int]] = []
    for count in range(1 << bits):
        below = bits
        for signal in inputs:
            below -= signal.width
            value = (count >> below) & ((1 << signal.width) - 1)
            circuit.values[circuit.places[signal.name].slot] = value
        circuit.settle()
        rows.append([circuit.values[slot] for slot in slots])
    return rows
