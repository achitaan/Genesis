#!/usr/bin/env python3
"""gates: a simulator for hierarchical logic circuits.

A chip definition is collected by a ChipBuilder, flattened into a Circuit of
numbered nets when it ends, and simulated by a Simulation after 'load'.
"""
import re
import sys
from collections import Counter
from dataclasses import dataclass

NAME_RE = re.compile(r"[a-z][a-z0-9]*")
PATH_RE = re.compile(r"[a-z][a-z0-9]*(\.[a-z][a-z0-9]*)*")
ASSIGNMENT_RE = re.compile(r"([a-z][a-z0-9]*)=([01])")
TICKS_RE = re.compile(r"[1-9][0-9]{0,3}")

# Primitive gate kinds: (number of inputs, function of input bits).
GATES = {
    "not": (1, lambda a: 1 - a),
    "and": (2, lambda a, b: a & b),
    "or": (2, lambda a, b: a | b),
    "xor": (2, lambda a, b: a ^ b),
}
REGISTER = "reg"
STAT_KINDS = ("not", "and", "or", "xor", REGISTER)
RESERVED_CHIP_NAMES = frozenset(STAT_KINDS) | {"in", "out", "chip", "end"}


class GateError(Exception):
    """The message is the E of 'line N: E'."""


def syntax_error():
    return GateError("syntax")


def is_name(word):
    return NAME_RE.fullmatch(word) is not None


@dataclass
class Part:
    kind: str
    label: str
    inputs: list
    outputs: list


@dataclass
class Circuit:
    """A flattened chip.  Signals that are one wire share a net number."""
    net_count: int
    paths: dict        # "label.signal" -> net
    inputs: list       # declared input names
    outputs: list      # declared output names
    gates: list        # (kind, input nets, output net), in dependency order
    registers: list    # (input net, output net)
    depth: int

    def stats(self):
        counts = Counter(kind for kind, _, _ in self.gates)
        counts[REGISTER] = len(self.registers)
        fields = [f"{kind}={counts[kind]}" for kind in STAT_KINDS]
        return " ".join(fields + [f"depth={self.depth}"])


def order_gates(gates):
    """Return (gates in dependency order, depth); raise on a gate-only cycle."""
    driver = {out: i for i, (_, _, out) in enumerate(gates)}
    waiting = [0] * len(gates)
    readers = [[] for _ in gates]
    for i, (_, inputs, _) in enumerate(gates):
        for net in inputs:
            if net in driver:
                waiting[i] += 1
                readers[driver[net]].append(i)
    level = [1] * len(gates)
    ready = [i for i, count in enumerate(waiting) if count == 0]
    for i in ready:  # the list grows while it is being walked
        for reader in readers[i]:
            level[reader] = max(level[reader], level[i] + 1)
            waiting[reader] -= 1
            if waiting[reader] == 0:
                ready.append(reader)
    if len(ready) != len(gates):
        raise GateError("loop")
    return [gates[i] for i in ready], max(level, default=0)


class ChipBuilder:
    """Collects and validates the lines of one definition."""

    def __init__(self, name, library):
        self.name = name
        self.library = library
        self.inputs = {}       # ordered sets
        self.outputs = {}
        self.driven = set()    # signals driven by some part
        self.labels = set()
        self.parts = []

    def add_inputs(self, signals):
        for signal in signals:
            if signal in self.inputs or signal in self.driven:
                raise GateError(f"duplicate {signal}")
            self.inputs[signal] = None

    def add_outputs(self, signals):
        for signal in signals:
            if signal in self.outputs:
                raise GateError(f"duplicate {signal}")
            self.outputs[signal] = None

    def pin_counts(self, kind):
        if kind == REGISTER:
            return 1, 1
        if kind in GATES:
            return GATES[kind][0], 1
        if kind in self.library:
            chip = self.library[kind]
            return len(chip.inputs), len(chip.outputs)
        raise GateError(f"unknown {kind}")

    def add_part(self, part):
        input_count, output_count = self.pin_counts(part.kind)
        if part.label in self.labels:
            raise GateError(f"duplicate {part.label}")
        if len(part.inputs) != input_count or len(part.outputs) != output_count:
            raise GateError("pins")
        for signal in part.outputs:
            if signal in self.inputs or signal in self.driven:
                raise GateError(f"duplicate {signal}")
            self.driven.add(signal)
        self.labels.add(part.label)
        self.parts.append(part)

    def build(self):
        for part in self.parts:
            for signal in part.inputs:
                if signal not in self.inputs and signal not in self.driven:
                    raise GateError(f"unknown {signal}")
        for signal in self.outputs:
            if signal not in self.driven:
                raise GateError(f"unknown {signal}")
        return self.flatten()

    def flatten(self):
        paths, gates, registers = {}, [], []
        net_count = 0

        def new_net():
            nonlocal net_count
            net_count += 1
            return net_count - 1

        def net_of(signal):
            if signal not in paths:
                paths[signal] = new_net()
            return paths[signal]

        for signal in self.inputs:
            net_of(signal)
        for part in self.parts:
            inputs = [net_of(s) for s in part.inputs]
            outputs = [net_of(s) for s in part.outputs]
            if part.kind == REGISTER:
                registers.append((inputs[0], outputs[0]))
            elif part.kind in GATES:
                gates.append((part.kind, tuple(inputs), outputs[0]))
            else:
                self.embed(part, inputs + outputs, paths, gates, registers, new_net)

        ordered, depth = order_gates(gates)
        return Circuit(net_count, paths, list(self.inputs), list(self.outputs),
                       ordered, registers, depth)

    def embed(self, part, outer_nets, paths, gates, registers, new_net):
        """Copy an inner chip, joining its pins to the connected outer nets."""
        chip = self.library[part.kind]
        pins = chip.inputs + chip.outputs
        # Pins of a completed chip are always distinct nets.
        mapping = {chip.paths[pin]: net for pin, net in zip(pins, outer_nets)}

        def translate(net):
            if net not in mapping:
                mapping[net] = new_net()
            return mapping[net]

        for path, net in chip.paths.items():
            paths[f"{part.label}.{path}"] = translate(net)
        for kind, inputs, output in chip.gates:
            gates.append((kind, tuple(map(translate, inputs)), translate(output)))
        for source, target in chip.registers:
            registers.append((translate(source), translate(target)))


class Simulation:
    def __init__(self, circuit):
        self.circuit = circuit
        self.time = 0
        self.stored_inputs = {name: 0 for name in circuit.inputs}
        self.register_bits = [0] * len(circuit.registers)
        self.faults = {}  # net -> forced bit

    def settle(self):
        """Return the value every reader sees on every net."""
        circuit, faults = self.circuit, self.faults
        values = [0] * circuit.net_count
        for name, bit in self.stored_inputs.items():
            values[circuit.paths[name]] = bit
        for (_, output), bit in zip(circuit.registers, self.register_bits):
            values[output] = bit
        for net, bit in faults.items():
            values[net] = bit
        for kind, inputs, output in circuit.gates:
            if output not in faults:
                values[output] = GATES[kind][1](*[values[n] for n in inputs])
        return values

    def net(self, path):
        if path not in self.circuit.paths:
            raise GateError(f"unknown {path}")
        return self.circuit.paths[path]

    def set_inputs(self, assignments):
        changes = {}
        for name, bit in assignments:
            if name not in self.stored_inputs:
                raise GateError(f"unknown {name}")
            if name in changes:
                raise GateError(f"duplicate {name}")
            changes[name] = bit
        self.stored_inputs.update(changes)

    def tick(self, steps):
        for _ in range(steps):
            values = self.settle()
            self.register_bits = [values[src] for src, _ in self.circuit.registers]
        self.time += steps

    def fault(self, path, bit):
        net = self.net(path)
        if bit is None:
            self.faults.pop(net, None)
        else:
            self.faults[net] = bit

    def peek(self, path):
        net = self.net(path)
        return f"{path}={self.settle()[net]}"

    def show(self):
        values = self.settle()

        def group(names):
            return " ".join(
                f"{n}={values[self.circuit.paths[n]]}" for n in names) or "-"

        return (f"t={self.time} | {group(self.circuit.inputs)}"
                f" | {group(self.circuit.outputs)}")


def parse_command(words):
    """Check the syntax of a command; return (name, argument)."""
    command, args = words[0], words[1:]
    if command in ("show", "stats") and not args:
        return command, None
    if command == "load" and len(args) == 1 and is_name(args[0]):
        return command, args[0]
    if command == "set" and args:
        matches = [ASSIGNMENT_RE.fullmatch(a) for a in args]
        if all(matches):
            return command, [(m.group(1), int(m.group(2))) for m in matches]
    if command == "tick" and len(args) == 1 and TICKS_RE.fullmatch(args[0]):
        return command, int(args[0])
    if command == "peek" and len(args) == 1 and PATH_RE.fullmatch(args[0]):
        return command, args[0]
    if (command == "fault" and len(args) == 2 and PATH_RE.fullmatch(args[0])
            and args[1] in ("0", "1", "off")):
        bit = None if args[1] == "off" else int(args[1])
        return command, (args[0], bit)
    raise syntax_error()


def parse_part(words):
    if words.count(">") != 1:
        raise syntax_error()
    arrow = words.index(">")
    head, outputs = words[:arrow], words[arrow + 1:]
    if len(head) < 3 or not outputs or not all(map(is_name, head + outputs)):
        raise syntax_error()
    return Part(head[0], head[1], head[2:], outputs)


class Interpreter:
    def __init__(self):
        self.library = {}       # name -> Circuit
        self.builder = None     # set while inside a definition
        self.skipping = False   # set after an error inside a definition
        self.simulation = None

    def feed(self, words):
        """Process one line; return an output line or None."""
        if self.skipping:
            self.skipping = words != ["end"]
            return None
        if self.builder:
            try:
                self.definition_line(words)
            except GateError:
                self.builder = None
                self.skipping = words != ["end"]
                raise
            return None
        if words[0] == "chip":
            self.start_chip(words)
            return None
        return self.command(words)

    def start_chip(self, words):
        if len(words) != 2 or not is_name(words[1]):
            raise syntax_error()
        name = words[1]
        if name in self.library or name in RESERVED_CHIP_NAMES:
            self.skipping = True
            raise GateError(f"duplicate {name}")
        self.builder = ChipBuilder(name, self.library)

    def definition_line(self, words):
        head, rest = words[0], words[1:]
        if head == "end":
            if rest:
                raise syntax_error()
            self.library[self.builder.name] = self.builder.build()
            self.builder = None
        elif head in ("in", "out"):
            if not rest or not all(map(is_name, rest)):
                raise syntax_error()
            if head == "in":
                self.builder.add_inputs(rest)
            else:
                self.builder.add_outputs(rest)
        elif head == "chip":
            raise syntax_error()
        else:
            self.builder.add_part(parse_part(words))

    def command(self, words):
        command, argument = parse_command(words)
        if command == "load":
            if argument not in self.library:
                raise GateError(f"unknown {argument}")
            self.simulation = Simulation(self.library[argument])
            return None
        simulation = self.simulation
        if simulation is None:
            raise GateError("empty")
        if command == "set":
            simulation.set_inputs(argument)
        elif command == "tick":
            simulation.tick(argument)
        elif command == "fault":
            simulation.fault(*argument)
        elif command == "peek":
            return simulation.peek(argument)
        elif command == "show":
            return simulation.show()
        else:
            return simulation.circuit.stats()
        return None


def main():
    interpreter = Interpreter()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        line = line.rstrip("\r")
        words = [w for w in line.split(" ") if w]
        if not words or line.startswith("#"):
            continue
        try:
            output = interpreter.feed(words)
        except GateError as error:
            output = f"line {number}: {error}"
        if output is not None:
            print(output)
    if interpreter.builder:
        print(f"open {interpreter.builder.name}")


if __name__ == "__main__":
    main()
