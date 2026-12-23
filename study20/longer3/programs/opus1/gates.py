"""Gates: a simulator for hierarchical logic circuits.

Chips are kept as written (Chip). "load" flattens one into a Circuit, where an
inner chip's pin and the outer signal connected to it share a single net.
"""

import re
import sys
from dataclasses import dataclass, field
from graphlib import CycleError, TopologicalSorter

NAME = r"[a-z][a-z0-9]*"
NAME_PATTERN = re.compile(NAME)
PATH_PATTERN = re.compile(rf"{NAME}(\.{NAME})*")
ASSIGNMENT_PATTERN = re.compile(rf"({NAME})=([01])")
TICKS_PATTERN = re.compile(r"[1-9][0-9]{0,3}")

REG = "reg"
# Output of each logic gate, indexed by 2 * first input + second input.
# "not" has its only input wired to both positions.
TRUTH_TABLES = {
    "not": (1, None, None, 0),
    "and": (0, 0, 0, 1),
    "or": (0, 1, 1, 1),
    "xor": (0, 1, 1, 0),
}
GATE_KINDS = (*TRUTH_TABLES, REG)
GATE_INPUTS = {"not": 1, "and": 2, "or": 2, "xor": 2, REG: 1}
STRUCTURE_WORDS = ("in", "out", "chip", "end")


class LineError(Exception):
    """A problem that rejects the current line."""


def unknown(name):
    return LineError(f"unknown {name}")


def duplicate(name):
    return LineError(f"duplicate {name}")


def require(condition):
    if not condition:
        raise LineError("syntax")


def require_names(words):
    require(words and all(NAME_PATTERN.fullmatch(word) for word in words))


# -------------------------------------------------------------- definitions


@dataclass
class Part:
    kind: str  # a gate kind, or the name of a chip
    label: str
    inputs: list
    outputs: list
    chip: "Chip | None"  # None for gates

    def dependencies(self):
        """Yield (output signal, input signals it depends on without a register)."""
        if self.chip is None:
            yield self.outputs[0], [] if self.kind == REG else self.inputs
            return
        outer = dict(zip(self.chip.inputs, self.inputs))
        for signal, pin in zip(self.outputs, self.chip.outputs):
            yield signal, [outer[p] for p in self.chip.passes[pin]]


@dataclass
class Chip:
    name: str
    inputs: list = field(default_factory=list)
    outputs: list = field(default_factory=list)
    parts: list = field(default_factory=list)
    # For each output, the inputs that reach it through no register.
    # Filled in by finish().
    passes: dict = field(default_factory=dict)
    driven: set = field(default_factory=set)  # signals that parts drive
    labels: set = field(default_factory=set)

    def add_inputs(self, names):
        for name in names:
            if name in self.inputs or name in self.driven:
                raise duplicate(name)
            self.inputs.append(name)

    def add_outputs(self, names):
        for name in names:
            if name in self.outputs:
                raise duplicate(name)
            self.outputs.append(name)

    def add_part(self, part):
        if part.label in self.labels:
            raise duplicate(part.label)
        if part.chip is None:
            pins = GATE_INPUTS[part.kind], 1
        else:
            pins = len(part.chip.inputs), len(part.chip.outputs)
        if (len(part.inputs), len(part.outputs)) != pins:
            raise LineError("pins")
        for name in part.outputs:
            if name in self.inputs or name in self.driven:
                raise duplicate(name)
            self.driven.add(name)
        self.labels.add(part.label)
        self.parts.append(part)

    def finish(self):
        """Check the completed definition and work out its passes."""
        inputs = set(self.inputs)
        for part in self.parts:
            for name in part.inputs:
                if name not in self.driven and name not in inputs:
                    raise unknown(name)
        for name in self.outputs:
            if name not in self.driven:
                raise unknown(name)

        # Inner chips have no loops themselves, so a loop in the flattened chip
        # always shows as a loop between signals at this level.
        dependencies = {}
        for part in self.parts:
            dependencies.update(part.dependencies())
        try:
            order = list(TopologicalSorter(dependencies).static_order())
        except CycleError:
            raise LineError("loop") from None

        # Sets of inputs as bit masks.
        reached_by = {name: 1 << i for i, name in enumerate(self.inputs)}
        for signal in order:
            if signal in inputs:
                continue
            mask = 0
            for source in dependencies[signal]:
                mask |= reached_by[source]
            reached_by[signal] = mask
        self.passes = {
            out: [n for i, n in enumerate(self.inputs) if reached_by[out] >> i & 1]
            for out in self.outputs
        }


# --------------------------------------------------------------- simulation


@dataclass
class Scope:
    """The signals and inner chips of one chip instance."""

    nets: dict  # signal name -> net number
    children: dict = field(default_factory=dict)  # label -> Scope


class Circuit:
    """A flattened, running instance of a chip."""

    def __init__(self, chip):
        self.chip = chip
        self.net_count = 0
        self.counts = dict.fromkeys(GATE_KINDS, 0)
        self.gates = []  # (truth table, first input, second input, output) nets
        self.registers = []  # (input, output) nets
        self.root = self._instantiate(chip, {n: self._new_net() for n in chip.inputs})
        self._order_gates()

        self.time = 0
        self.stored_inputs = dict.fromkeys(chip.inputs, 0)
        self.stored_bits = [0] * len(self.registers)
        self.faults = {}  # net -> forced value
        self.values = [0] * self.net_count
        self._settle()

    # Construction

    def _new_net(self):
        self.net_count += 1
        return self.net_count - 1

    def _instantiate(self, chip, pin_nets):
        """Add a chip whose pins are already attached to the nets given."""
        nets = dict(pin_nets)
        for part in chip.parts:
            for name in part.outputs:
                if name not in nets:
                    nets[name] = self._new_net()
        scope = Scope(nets)
        for part in chip.parts:
            inputs = [nets[name] for name in part.inputs]
            outputs = [nets[name] for name in part.outputs]
            if part.chip is None:
                self._add_gate(part.kind, inputs, outputs[0])
            else:
                pins = dict(zip(part.chip.inputs, inputs))
                pins.update(zip(part.chip.outputs, outputs))
                scope.children[part.label] = self._instantiate(part.chip, pins)
        return scope

    def _add_gate(self, kind, inputs, output):
        self.counts[kind] += 1
        if kind == REG:
            self.registers.append((inputs[0], output))
        else:
            self.gates.append((TRUTH_TABLES[kind], inputs[0], inputs[-1], output))

    def _order_gates(self):
        """Sort the gates so that each follows the gates it reads from."""
        by_output = {gate[3]: gate for gate in self.gates}
        graph = {out: (a, b) for _, a, b, out in self.gates}
        order = TopologicalSorter(graph).static_order()
        self.gates = [by_output[net] for net in order if net in by_output]

    # Behaviour

    def _settle(self):
        """Recompute every net from the stored state and the faults."""
        values, faults = self.values, self.faults
        for name, bit in self.stored_inputs.items():
            values[self.root.nets[name]] = bit
        for (_, output), bit in zip(self.registers, self.stored_bits):
            values[output] = bit
        for net, bit in faults.items():
            values[net] = bit
        for table, a, b, output in self.gates:
            if output not in faults:
                values[output] = table[2 * values[a] + values[b]]

    def find_net(self, path):
        *labels, signal = path.split(".")
        scope = self.root
        for label in labels:
            scope = scope.children.get(label)
            if scope is None:
                raise unknown(path)
        if signal not in scope.nets:
            raise unknown(path)
        return scope.nets[signal]

    def set_inputs(self, bits):
        self.stored_inputs.update(bits)
        self._settle()

    def tick(self, steps):
        self.time += steps
        for _ in range(steps):
            bits = [self.values[source] for source, _ in self.registers]
            if bits == self.stored_bits:
                break  # steady: the remaining steps change nothing
            self.stored_bits = bits
            self._settle()

    def force(self, net, bit):
        """Force a net to a bit, or release it if bit is None."""
        if bit is None:
            self.faults.pop(net, None)
        else:
            self.faults[net] = bit
        self._settle()

    def depth(self):
        """The most logic gates on any path through no register."""
        depths = [0] * self.net_count
        for _, a, b, output in self.gates:
            depths[output] = 1 + max(depths[a], depths[b])
        return max(depths, default=0)

    # Reports

    def show(self):
        def group(names):
            nets = self.root.nets
            return " ".join(f"{n}={self.values[nets[n]]}" for n in names) or "-"

        return f"t={self.time} | {group(self.chip.inputs)} | {group(self.chip.outputs)}"

    def stats(self):
        counts = " ".join(f"{kind}={n}" for kind, n in self.counts.items())
        return f"{counts} depth={self.depth()}"


# -------------------------------------------------------------- interpreter


class Interpreter:
    def __init__(self):
        self.chips = {}
        self.definition = None  # the Chip being defined
        self.skipping = False  # discarding lines through the next "end"
        self.circuit = None
        self.output = []
        self.commands = {
            "chip": self.start_chip,
            "load": self.load,
            "set": self.set,
            "tick": self.tick,
            "fault": self.fault,
            "peek": self.peek,
            "show": self.show,
            "stats": self.stats,
        }

    def run(self, source):
        for number, line in enumerate(source.split("\n"), 1):
            words = [word for word in line.split(" ") if word]
            if not words or line.startswith("#"):
                continue
            try:
                self.process(words)
            except LineError as error:
                self.output.append(f"line {number}: {error}")
        if self.definition is not None:
            self.output.append(f"open {self.definition.name}")
        return self.output

    def process(self, words):
        if self.skipping:
            self.skipping = words != ["end"]
        elif self.definition is not None:
            try:
                self.definition_line(words)
            except LineError:
                self.definition = None
                self.skipping = words != ["end"]
                raise
        else:
            keyword, *arguments = words
            require(keyword in self.commands)
            self.commands[keyword](arguments)

    # Definitions

    def start_chip(self, arguments):
        require(len(arguments) == 1)
        require_names(arguments)
        name = arguments[0]
        if name in self.chips or name in GATE_KINDS or name in STRUCTURE_WORDS:
            self.skipping = True
            raise duplicate(name)
        self.definition = Chip(name)

    def definition_line(self, words):
        keyword, *arguments = words
        if words == ["end"]:
            self.definition.finish()
            self.chips[self.definition.name] = self.definition
            self.definition = None
        elif keyword == "in":
            require_names(arguments)
            self.definition.add_inputs(arguments)
        elif keyword == "out":
            require_names(arguments)
            self.definition.add_outputs(arguments)
        else:
            self.definition.add_part(self.parse_part(words))

    def parse_part(self, words):
        require(words.count(">") == 1 and words[0] not in STRUCTURE_WORDS)
        arrow = words.index(">")
        head, inputs, outputs = words[:2], words[2:arrow], words[arrow + 1 :]
        for names in (head, inputs, outputs):
            require_names(names)
        kind, label = head
        if kind not in GATE_KINDS and kind not in self.chips:
            raise unknown(kind)
        return Part(kind, label, inputs, outputs, self.chips.get(kind))

    # Commands

    def loaded(self):
        if self.circuit is None:
            raise LineError("empty")
        return self.circuit

    def load(self, arguments):
        require(len(arguments) == 1)
        require_names(arguments)
        name = arguments[0]
        if name not in self.chips:
            raise unknown(name)
        self.circuit = Circuit(self.chips[name])

    def set(self, arguments):
        matches = [ASSIGNMENT_PATTERN.fullmatch(word) for word in arguments]
        require(matches and all(matches))
        circuit = self.loaded()
        bits = {}
        for match in matches:
            name, bit = match.groups()
            if name not in circuit.stored_inputs:
                raise unknown(name)
            if name in bits:
                raise duplicate(name)
            bits[name] = int(bit)
        circuit.set_inputs(bits)

    def tick(self, arguments):
        require(len(arguments) == 1 and TICKS_PATTERN.fullmatch(arguments[0]))
        self.loaded().tick(int(arguments[0]))

    def fault(self, arguments):
        require(len(arguments) == 2 and arguments[1] in ("0", "1", "off"))
        path, value = arguments
        require(PATH_PATTERN.fullmatch(path))
        circuit = self.loaded()
        circuit.force(circuit.find_net(path), None if value == "off" else int(value))

    def peek(self, arguments):
        require(len(arguments) == 1 and PATH_PATTERN.fullmatch(arguments[0]))
        circuit = self.loaded()
        value = circuit.values[circuit.find_net(arguments[0])]
        self.output.append(f"{arguments[0]}={value}")

    def show(self, arguments):
        require(not arguments)
        self.output.append(self.loaded().show())

    def stats(self, arguments):
        require(not arguments)
        self.output.append(self.loaded().stats())


def main():
    sys.setrecursionlimit(1_000_000)  # chips may nest deeply
    for line in Interpreter().run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
