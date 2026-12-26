#!/usr/bin/env python3
"""gates: a simulator for hierarchical logic circuits.

A chip definition is collected line by line (ChipBuilder), flattened into a
netlist (Circuit) when it ends, and simulated by an Instance after "load".
"""

import re
import sys
from dataclasses import dataclass, field

NAME = r"[a-z][a-z0-9]*"
NAME_PATTERN = re.compile(NAME)
PATH_PATTERN = re.compile(rf"{NAME}(\.{NAME})*")
ASSIGNMENT_PATTERN = re.compile(rf"({NAME})=([01])")
TICKS_PATTERN = re.compile(r"[1-9][0-9]{0,3}")

GATES = {
    "not": lambda a: a ^ 1,
    "and": lambda a, b: a & b,
    "or": lambda a, b: a | b,
    "xor": lambda a, b: a ^ b,
}
PIN_COUNTS = {"not": (1, 1), "reg": (1, 1),
              "and": (2, 1), "or": (2, 1), "xor": (2, 1)}
KEYWORDS = ("in", "out", "chip", "end")


class GateError(Exception):
    """A line error; the message is the E of "line N: E"."""


def syntax_error():
    return GateError("syntax")


def is_name(word):
    return NAME_PATTERN.fullmatch(word) is not None


# ---------------------------------------------------------------- definitions

@dataclass
class Part:
    kind: str
    label: str
    inputs: list
    outputs: list


@dataclass
class Chip:
    name: str
    inputs: list = field(default_factory=list)
    outputs: list = field(default_factory=list)
    parts: list = field(default_factory=list)
    circuit: object = None      # filled in when the definition ends


class ChipBuilder:
    """Accumulates and checks the lines of one definition."""

    def __init__(self, name, library):
        self.chip = Chip(name)
        self.library = library
        self.driven = set()     # inputs and part outputs
        self.labels = set()

    def add_line(self, words):
        """Handle an inner line other than "end"."""
        head = words[0]
        if head in ("in", "out"):
            signals = words[1:]
            if not signals or not all(map(is_name, signals)):
                raise syntax_error()
            add = self.add_input if head == "in" else self.add_output
            for signal in signals:
                add(signal)
        else:
            self.add_part(words)

    def add_input(self, signal):
        self.drive(signal)
        self.chip.inputs.append(signal)

    def add_output(self, signal):
        if signal in self.chip.outputs:
            raise GateError(f"duplicate {signal}")
        self.chip.outputs.append(signal)

    def drive(self, signal):
        if signal in self.driven:
            raise GateError(f"duplicate {signal}")
        self.driven.add(signal)

    def add_part(self, words):
        if words.count(">") != 1:
            raise syntax_error()
        arrow = words.index(">")
        inputs, outputs = words[2:arrow], words[arrow + 1:]
        if (arrow < 3 or not outputs or words[0] in KEYWORDS
                or not all(map(is_name, words[:2] + inputs + outputs))):
            raise syntax_error()
        kind, label = words[0], words[1]

        if kind in PIN_COUNTS:
            counts = PIN_COUNTS[kind]
        elif kind in self.library:
            inner = self.library[kind]
            counts = (len(inner.inputs), len(inner.outputs))
        else:
            raise GateError(f"unknown {kind}")
        if label in self.labels:
            raise GateError(f"duplicate {label}")
        if (len(inputs), len(outputs)) != counts:
            raise GateError("pins")
        for signal in outputs:
            self.drive(signal)
        self.labels.add(label)
        self.chip.parts.append(Part(kind, label, inputs, outputs))

    def finish(self):
        """Run the checks of "end" and return the completed chip."""
        chip = self.chip
        for part in chip.parts:
            for signal in part.inputs:
                if signal not in self.driven:
                    raise GateError(f"unknown {signal}")
        part_driven = {s for part in chip.parts for s in part.outputs}
        for signal in chip.outputs:
            if signal not in part_driven:
                raise GateError(f"unknown {signal}")
        chip.circuit = Circuit(chip, self.library)
        return chip


# ---------------------------------------------------------------- flattening

@dataclass
class Scope:
    """Names visible inside one chip instance."""
    signals: dict = field(default_factory=dict)    # name -> net number
    children: dict = field(default_factory=dict)   # label -> Scope


class Circuit:
    """The flattened netlist of a chip. Raises GateError on a loop."""

    def __init__(self, chip, library):
        self.net_count = 0
        self.gates = []        # (kind, input nets, output net)
        self.registers = []    # (input net, output net)
        self.counts = dict.fromkeys(("not", "and", "or", "xor", "reg"), 0)
        self.root = self._instantiate(chip, {}, library)
        self.inputs = [(name, self.root.signals[name]) for name in chip.inputs]
        self.outputs = [(name, self.root.signals[name])
                        for name in chip.outputs]
        self.depth = self._order_gates()

    def _new_net(self):
        self.net_count += 1
        return self.net_count - 1

    def _instantiate(self, chip, pins, library):
        """Expand one chip; pins maps its pin names to the outer nets."""
        scope = Scope(dict(pins))

        def net(name):
            if name not in scope.signals:
                scope.signals[name] = self._new_net()
            return scope.signals[name]

        for name in chip.inputs:
            net(name)
        for part in chip.parts:
            inputs = [net(name) for name in part.inputs]
            outputs = [net(name) for name in part.outputs]
            if part.kind in PIN_COUNTS:
                self.counts[part.kind] += 1
                if part.kind == "reg":
                    self.registers.append((inputs[0], outputs[0]))
                else:
                    self.gates.append((part.kind, inputs, outputs[0]))
            else:
                inner = library[part.kind]
                inner_pins = dict(zip(inner.inputs + inner.outputs,
                                      inputs + outputs))
                scope.children[part.label] = self._instantiate(
                    inner, inner_pins, library)
        return scope

    def _order_gates(self):
        """Sort gates topologically and return the logic depth."""
        producer = {gate[2]: index for index, gate in enumerate(self.gates)}
        consumers = [[] for _ in self.gates]
        waiting = [0] * len(self.gates)
        for index, (_, inputs, _) in enumerate(self.gates):
            for net in inputs:
                if net in producer:
                    consumers[producer[net]].append(index)
                    waiting[index] += 1

        ready = [i for i, count in enumerate(waiting) if count == 0]
        net_depth = [0] * self.net_count
        ordered = []
        while ready:
            index = ready.pop()
            _, inputs, output = self.gates[index]
            ordered.append(self.gates[index])
            net_depth[output] = 1 + max(net_depth[n] for n in inputs)
            for consumer in consumers[index]:
                waiting[consumer] -= 1
                if waiting[consumer] == 0:
                    ready.append(consumer)
        if len(ordered) != len(self.gates):
            raise GateError("loop")
        self.gates = ordered
        return max(net_depth, default=0)

    def find(self, path):
        """Return the net named by a dotted path."""
        *labels, signal = path.split(".")
        scope = self.root
        for label in labels:
            scope = scope.children.get(label)
            if scope is None:
                raise GateError(f"unknown {path}")
        if signal not in scope.signals:
            raise GateError(f"unknown {path}")
        return scope.signals[signal]


# ---------------------------------------------------------------- simulation

class Instance:
    """One loaded circuit with its state."""

    def __init__(self, circuit):
        self.circuit = circuit
        self.time = 0
        self.inputs = {net: 0 for _, net in circuit.inputs}
        self.registers = [0] * len(circuit.registers)
        self.faults = {}                  # net -> forced bit
        self.values = None                # None means "needs settling"

    def settle(self):
        if self.values is not None:
            return self.values
        values = [0] * self.circuit.net_count
        for net, bit in self.inputs.items():
            values[net] = bit
        for (_, output), bit in zip(self.circuit.registers, self.registers):
            values[output] = bit
        for net, bit in self.faults.items():
            values[net] = bit
        for kind, inputs, output in self.circuit.gates:
            if output not in self.faults:
                values[output] = GATES[kind](*[values[n] for n in inputs])
        self.values = values
        return values

    def set_inputs(self, assignments):
        nets = dict(self.circuit.inputs)
        chosen = {}
        for name, bit in assignments:
            if name not in nets:
                raise GateError(f"unknown {name}")
            if nets[name] in chosen:
                raise GateError(f"duplicate {name}")
            chosen[nets[name]] = bit
        self.inputs.update(chosen)
        self.values = None

    def tick(self, steps):
        self.time += steps
        for _ in range(steps):
            values = self.settle()
            loaded = [values[source] for source, _ in self.circuit.registers]
            if loaded == self.registers:
                break       # a fixed point: later steps change nothing
            self.registers = loaded
            self.values = None

    def set_fault(self, path, bit):
        net = self.circuit.find(path)
        if bit is None:
            self.faults.pop(net, None)
        else:
            self.faults[net] = bit
        self.values = None

    def peek(self, path):
        net = self.circuit.find(path)
        return f"{path}={self.settle()[net]}"

    def show(self):
        values = self.settle()

        def group(pins):
            return " ".join(f"{n}={values[net]}" for n, net in pins) or "-"
        return (f"t={self.time} | {group(self.circuit.inputs)}"
                f" | {group(self.circuit.outputs)}")

    def stats(self):
        counts = " ".join(f"{kind}={count}"
                          for kind, count in self.circuit.counts.items())
        return f"{counts} depth={self.circuit.depth}"


# ---------------------------------------------------------------- interpreter

class Simulator:
    """Feeds input lines to the current definition or runs commands."""

    def __init__(self):
        self.library = {}
        self.builder = None       # set while inside a definition
        self.skipping = False     # discarding the rest of a bad definition
        self.instance = None

    def feed(self, words):
        if self.skipping:
            self.skipping = words != ["end"]
        elif self.builder:
            self.definition_line(words)
        elif words[0] == "chip":
            self.start_chip(words)
        else:
            self.command(words)

    def open_chip(self):
        return self.builder.chip.name if self.builder else None

    def definition_line(self, words):
        try:
            if words == ["end"]:
                builder, self.builder = self.builder, None
                chip = builder.finish()
                self.library[chip.name] = chip
            elif words[0] == "end":
                raise syntax_error()
            else:
                self.builder.add_line(words)
        except GateError:
            # An error on "end" has already closed the definition.
            if self.builder:
                self.builder = None
                self.skipping = True
            raise

    def start_chip(self, words):
        if len(words) != 2 or not is_name(words[1]):
            raise syntax_error()
        name = words[1]
        if name in self.library or name in PIN_COUNTS or name in KEYWORDS:
            self.skipping = True
            raise GateError(f"duplicate {name}")
        self.builder = ChipBuilder(name, self.library)

    def command(self, words):
        verb, args = words[0], words[1:]
        if verb == "load":
            self.load(args)
            return
        action = self.parse_command(verb, args)
        if self.instance is None:
            raise GateError("empty")
        output = action(self.instance)
        if output is not None:
            print(output)

    def load(self, args):
        if len(args) != 1 or not is_name(args[0]):
            raise syntax_error()
        if args[0] not in self.library:
            raise GateError(f"unknown {args[0]}")
        self.instance = Instance(self.library[args[0]].circuit)

    @staticmethod
    def parse_command(verb, args):
        """Check syntax and return a function acting on the instance."""
        if verb == "set" and args:
            matches = [ASSIGNMENT_PATTERN.fullmatch(a) for a in args]
            if all(matches):
                pairs = [(m[1], int(m[2])) for m in matches]
                return lambda instance: instance.set_inputs(pairs)
        elif (verb == "tick" and len(args) == 1
                and TICKS_PATTERN.fullmatch(args[0])):
            return lambda instance: instance.tick(int(args[0]))
        elif (verb == "fault" and len(args) == 2
                and PATH_PATTERN.fullmatch(args[0])
                and args[1] in ("0", "1", "off")):
            bit = None if args[1] == "off" else int(args[1])
            return lambda instance: instance.set_fault(args[0], bit)
        elif (verb == "peek" and len(args) == 1
                and PATH_PATTERN.fullmatch(args[0])):
            return lambda instance: instance.peek(args[0])
        elif verb == "show" and not args:
            return Instance.show
        elif verb == "stats" and not args:
            return Instance.stats
        raise syntax_error()


def main():
    sys.setrecursionlimit(20000)
    simulator = Simulator()
    for number, line in enumerate(sys.stdin.read().split("\n"), start=1):
        words = [word for word in line.split(" ") if word]
        if not words or line.startswith("#"):
            continue
        try:
            simulator.feed(words)
        except GateError as error:
            print(f"line {number}: {error}")
    if simulator.open_chip():
        print(f"open {simulator.open_chip()}")


if __name__ == "__main__":
    main()
