"""gates: a simulator for hierarchical logic circuits.

A completed chip is stored flattened: every signal of the chip and of its
inner chips maps to a net number, and pins share the net of the signal they
are connected to. Loop detection, statistics and simulation all work on that
flat form. The Workbench reads lines and passes them to the chip definition in
progress (ChipBuilder) or to the loaded circuit (Instance).
"""

import re
import sys
from collections import Counter
from dataclasses import dataclass

NAME = re.compile(r"[a-z][a-z0-9]*")
PATH = re.compile(r"[a-z][a-z0-9]*(\.[a-z][a-z0-9]*)*")
ASSIGNMENT = re.compile(r"([a-z][a-z0-9]*)=([01])")
TICKS = re.compile(r"[1-9][0-9]{0,3}")

REG = "reg"
GATE_INPUTS = {"not": 1, "and": 2, "or": 2, "xor": 2, REG: 1}
STATS_ORDER = ("not", "and", "or", "xor", REG)
RESERVED_CHIP_NAMES = frozenset(GATE_INPUTS) | {"in", "out", "chip", "end"}


class CommandError(Exception):
    """A problem with a line; its text is the E of "line N: E"."""


def syntax_error():
    return CommandError("syntax")


def unknown(name):
    return CommandError(f"unknown {name}")


def duplicate(name):
    return CommandError(f"duplicate {name}")


def require(condition):
    if not condition:
        raise syntax_error()


def all_names(words):
    return all(NAME.fullmatch(word) for word in words)


# --- Circuits ---------------------------------------------------------------


@dataclass(frozen=True)
class Gate:
    kind: str
    inputs: tuple[int, ...]
    output: int


@dataclass(frozen=True)
class Chip:
    """A completed chip, flattened down to gates and registers."""

    inputs: list[str]
    outputs: list[str]
    nets: dict[str, int]  # signal path -> net
    net_count: int
    logic: list[Gate]  # every gate but registers, each after those it reads
    registers: list[Gate]

    def stats(self):
        counts = Counter(gate.kind for gate in self.logic + self.registers)
        depth = [0] * self.net_count
        for gate in self.logic:
            depth[gate.output] = 1 + max(depth[net] for net in gate.inputs)
        numbers = " ".join(f"{kind}={counts[kind]}" for kind in STATS_ORDER)
        return f"{numbers} depth={max(depth, default=0)}"


def sort_logic(gates, net_count):
    """Order gates so that each follows its sources; "loop" if impossible."""
    readers = [[] for _ in range(net_count)]
    driven = {gate.output for gate in gates}
    waiting = {}
    for gate in gates:
        sources = [net for net in gate.inputs if net in driven]
        waiting[gate.output] = len(sources)
        for net in sources:
            readers[net].append(gate)
    order = [gate for gate in gates if not waiting[gate.output]]
    for gate in order:  # grows while iterating
        for reader in readers[gate.output]:
            waiting[reader.output] -= 1
            if not waiting[reader.output]:
                order.append(reader)
    if len(order) < len(gates):
        raise CommandError("loop")
    return order


@dataclass(frozen=True)
class Part:
    kind: str
    label: str
    inputs: list[str]
    outputs: list[str]


class ChipBuilder:
    """A chip definition in progress."""

    def __init__(self, name, library):
        self.name = name
        self._library = library
        self._inputs = {}  # dicts used as ordered sets
        self._outputs = {}
        self._parts = []
        self._labels = set()
        self._driven = set()  # signals that are part outputs

    def add_line(self, words):
        """Handle any line of the definition other than "end"."""
        keyword, *rest = words
        if keyword in ("in", "out"):
            require(rest and all_names(rest))
            if keyword == "in":
                self._add_inputs(rest)
            else:
                self._add_outputs(rest)
        else:
            self._add_part(self._parse_part(words))

    def _add_inputs(self, names):
        for name in names:
            self._check_undriven(name)
            self._inputs[name] = True

    def _add_outputs(self, names):
        for name in names:
            if name in self._outputs:
                raise duplicate(name)
            self._outputs[name] = True

    @staticmethod
    def _parse_part(words):
        require(words.count(">") == 1)
        arrow = words.index(">")
        left, outputs = words[:arrow], words[arrow + 1:]
        require(len(left) >= 3 and outputs and all_names(left + outputs))
        require(left[0] not in ("chip", "end"))
        return Part(left[0], left[1], left[2:], outputs)

    def _add_part(self, part):
        if part.kind not in GATE_INPUTS and part.kind not in self._library:
            raise unknown(part.kind)
        if part.label in self._labels:
            raise duplicate(part.label)
        if (len(part.inputs), len(part.outputs)) != self._pin_counts(part.kind):
            raise CommandError("pins")
        for name in part.outputs:
            self._check_undriven(name)
            self._driven.add(name)
        self._labels.add(part.label)
        self._parts.append(part)

    def _pin_counts(self, kind):
        if kind in GATE_INPUTS:
            return GATE_INPUTS[kind], 1
        chip = self._library[kind]
        return len(chip.inputs), len(chip.outputs)

    def _check_undriven(self, name):
        if name in self._inputs or name in self._driven:
            raise duplicate(name)

    def finish(self):
        """Handle "end": check the definition and flatten it."""
        for part in self._parts:
            for name in part.inputs:
                if name not in self._inputs and name not in self._driven:
                    raise unknown(name)
        for name in self._outputs:
            if name not in self._driven:
                raise unknown(name)
        return self._flatten()

    def _flatten(self):
        # Every signal is an input or a part output once the checks passed.
        signals = [*self._inputs]
        for part in self._parts:
            signals += part.outputs
        nets = {name: net for net, name in enumerate(signals)}
        net_count = len(nets)
        gates = []
        for part in self._parts:
            pins = [nets[name] for name in part.inputs + part.outputs]
            if part.kind in GATE_INPUTS:
                gates.append(Gate(part.kind, tuple(pins[:-1]), pins[-1]))
                continue
            chip = self._library[part.kind]
            translation, net_count = place_chip(chip, pins, net_count)
            for path, net in chip.nets.items():
                nets[f"{part.label}.{path}"] = translation[net]
            gates += [
                Gate(gate.kind, tuple(translation[net] for net in gate.inputs),
                     translation[gate.output])
                for gate in chip.logic + chip.registers
            ]
        logic = [gate for gate in gates if gate.kind != REG]
        registers = [gate for gate in gates if gate.kind == REG]
        return Chip([*self._inputs], [*self._outputs], nets, net_count,
                    sort_logic(logic, net_count), registers)


def place_chip(chip, pins, net_count):
    """Map an inner chip's nets to outer nets.

    Pins take the outer nets they are connected to; other nets get new numbers
    from net_count up. Returns the mapping and the new net count.
    """
    translation = [None] * chip.net_count
    for name, outer_net in zip(chip.inputs + chip.outputs, pins):
        translation[chip.nets[name]] = outer_net
    for net, outer_net in enumerate(translation):
        if outer_net is None:
            translation[net] = net_count
            net_count += 1
    return translation, net_count


# --- Simulation -------------------------------------------------------------


class Instance:
    """A loaded chip with its stored inputs, register bits, time and faults."""

    def __init__(self, chip):
        self.chip = chip
        self._time = 0
        self._inputs = dict.fromkeys(chip.inputs, 0)
        self._bits = [0] * len(chip.registers)
        self._faults = {}  # net -> forced value
        self._values = [0] * chip.net_count
        self._settle()

    def net(self, path):
        if path not in self.chip.nets:
            raise unknown(path)
        return self.chip.nets[path]

    def set_inputs(self, pairs):
        seen = set()
        for name, _ in pairs:
            if name not in self._inputs:
                raise unknown(name)
            if name in seen:
                raise duplicate(name)
            seen.add(name)
        self._inputs.update(pairs)
        self._settle()

    def set_fault(self, path, value):
        """Force a signal to value, or release it if value is None."""
        net = self.net(path)
        if value is None:
            self._faults.pop(net, None)
        else:
            self._faults[net] = value
        self._settle()

    def tick(self, count):
        self._time += count
        for _ in range(count):
            bits = [self._values[reg.inputs[0]] for reg in self.chip.registers]
            if bits == self._bits:
                break  # a steady state: further steps change nothing
            self._bits = bits
            self._settle()

    def peek(self, path):
        return self._values[self.net(path)]

    def show(self):
        groups = [
            " ".join(f"{name}={self.peek(name)}" for name in names) or "-"
            for names in (self.chip.inputs, self.chip.outputs)
        ]
        return " | ".join([f"t={self._time}", *groups])

    def _settle(self):
        """Recompute every net from the inputs, register bits and faults."""
        values, faults = self._values, self._faults
        for name, value in self._inputs.items():
            values[self.chip.nets[name]] = value
        for register, bit in zip(self.chip.registers, self._bits):
            values[register.output] = bit
        for net, value in faults.items():
            values[net] = value
        for gate in self.chip.logic:
            if gate.output in faults:
                continue
            first = values[gate.inputs[0]]
            if gate.kind == "not":
                result = 1 - first
            elif gate.kind == "and":
                result = first & values[gate.inputs[1]]
            elif gate.kind == "or":
                result = first | values[gate.inputs[1]]
            else:
                result = first ^ values[gate.inputs[1]]
            values[gate.output] = result


# --- Commands ---------------------------------------------------------------


class Workbench:
    """Interprets lines; methods return the text to print, or None."""

    def __init__(self):
        self._library = {}
        self._builder = None
        self._skipping = False
        self._instance = None
        self._commands = {
            "chip": self._chip,
            "load": self._load,
            "set": self._set,
            "tick": self._tick,
            "fault": self._fault,
            "peek": self._peek,
            "show": self._show,
            "stats": self._stats,
        }

    @property
    def open_chip(self):
        """The name of the chip being defined, or None."""
        return self._builder.name if self._builder else None

    def execute(self, words):
        if self._skipping:
            self._skipping = words != ["end"]
            return None
        if self._builder:
            self._define(words)
            return None
        command, *arguments = words
        require(command in self._commands)
        return self._commands[command](arguments)

    def _define(self, words):
        builder = self._builder
        if words == ["end"]:
            self._builder = None
            self._library[builder.name] = builder.finish()
            return
        try:
            builder.add_line(words)
        except CommandError:
            self._builder = None
            self._skipping = True
            raise

    def _chip(self, arguments):
        require(len(arguments) == 1 and all_names(arguments))
        name = arguments[0]
        if name in self._library or name in RESERVED_CHIP_NAMES:
            self._skipping = True
            raise duplicate(name)
        self._builder = ChipBuilder(name, self._library)

    def _load(self, arguments):
        require(len(arguments) == 1 and all_names(arguments))
        name = arguments[0]
        if name not in self._library:
            raise unknown(name)
        self._instance = Instance(self._library[name])

    def _loaded(self):
        if self._instance is None:
            raise CommandError("empty")
        return self._instance

    def _set(self, arguments):
        matches = [ASSIGNMENT.fullmatch(word) for word in arguments]
        require(matches and all(matches))
        self._loaded().set_inputs([(m[1], int(m[2])) for m in matches])

    def _tick(self, arguments):
        require(len(arguments) == 1 and TICKS.fullmatch(arguments[0]))
        self._loaded().tick(int(arguments[0]))

    def _fault(self, arguments):
        require(len(arguments) == 2 and PATH.fullmatch(arguments[0]))
        require(arguments[1] in ("0", "1", "off"))
        path, value = arguments
        self._loaded().set_fault(path, None if value == "off" else int(value))

    def _peek(self, arguments):
        require(len(arguments) == 1 and PATH.fullmatch(arguments[0]))
        return f"{arguments[0]}={self._loaded().peek(arguments[0])}"

    def _show(self, arguments):
        require(not arguments)
        return self._loaded().show()

    def _stats(self, arguments):
        require(not arguments)
        return self._loaded().chip.stats()


def run(text):
    """Execute every line of text and yield the output lines."""
    workbench = Workbench()
    for number, line in enumerate(text.split("\n"), 1):
        words = [word for word in line.split(" ") if word]
        if not words or line.startswith("#"):
            continue
        try:
            output = workbench.execute(words)
        except CommandError as error:
            output = f"line {number}: {error}"
        if output is not None:
            yield output
    if workbench.open_chip:
        yield f"open {workbench.open_chip}"


def main():
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
