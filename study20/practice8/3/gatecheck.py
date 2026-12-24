#!/usr/bin/env python3
"""Analyse combinational logic circuits.

A netlist has one statement per line; ``circuit NAME`` starts a new one:

    circuit half_adder
    input a b
    sum = XOR a b
    carry = AND a b
    output sum carry

For each circuit the program reports structural problems, logic depth, the
critical path, unused parts, duplicate and constant gates, and a truth table.
"""

from __future__ import annotations

import sys
from abc import ABC, abstractmethod
from functools import cached_property, reduce
from itertools import product
from operator import xor
from typing import ClassVar, Iterator, Sequence

TABLE_LIMIT = 4     # most inputs for which the table is printed
EVAL_LIMIT = 12     # most inputs for which the table is computed


class NetlistError(Exception):
    pass


class Node(ABC):
    """A named signal and the signals that drive it."""

    delay: ClassVar[int] = 0

    def __init__(self, name: str, sources: Sequence[str] = ()):
        self.name = name
        self.sources = tuple(sources)

    @abstractmethod
    def evaluate(self, values: Sequence[bool]) -> bool:
        """Compute the output from the values of the sources."""

    @property
    def signature(self) -> tuple:
        """Equal signatures mean the two nodes always agree."""
        return (type(self).__name__, self.sources)


class Input(Node):
    def evaluate(self, values):
        raise AssertionError("inputs are assigned, not evaluated")


class Gate(Node):
    delay = 1
    min_inputs: ClassVar[int] = 2
    max_inputs: ClassVar[int | None] = None
    registry: ClassVar[dict[str, type[Gate]]] = {}

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if not cls.__name__.startswith("_"):
            Gate.registry[cls.__name__.upper()] = cls

    def __init__(self, name, sources):
        super().__init__(name, sources)
        count, most = len(self.sources), self.max_inputs
        if count < self.min_inputs or (most is not None and count > most):
            kind = type(self).__name__.upper()
            raise NetlistError(f"{kind} gate {name!r} cannot take {count} inputs")


class _Symmetric(Gate):
    """A gate whose inputs may be listed in any order."""

    @property
    def signature(self):
        return (type(self).__name__, tuple(sorted(self.sources)))


class And(_Symmetric):
    def evaluate(self, values):
        return all(values)


class Or(_Symmetric):
    def evaluate(self, values):
        return any(values)


class Xor(_Symmetric):
    delay = 2

    def evaluate(self, values):
        return reduce(xor, values)


class Nand(And):
    def evaluate(self, values):
        return not super().evaluate(values)


class Nor(Or):
    def evaluate(self, values):
        return not super().evaluate(values)


class Not(Gate):
    min_inputs = max_inputs = 1

    def evaluate(self, values):
        return not values[0]


class Mux(Gate):
    """MUX select when_false when_true"""

    min_inputs = max_inputs = 3
    delay = 2

    def evaluate(self, values):
        select, low, high = values
        return high if select else low


class Circuit:
    def __init__(self, name: str):
        self.name = name
        self.nodes: dict[str, Node] = {}
        self.outputs: list[str] = []
        self.errors: list[str] = []

    def add(self, node: Node) -> None:
        if node.name in self.nodes:
            raise NetlistError(f"signal {node.name!r} is driven twice")
        self.nodes[node.name] = node

    def parse_line(self, words: list[str]) -> None:
        match words:
            case ["input", *names] if names:
                for name in names:
                    self.add(Input(name))
            case ["output", *names] if names:
                self.outputs += [n for n in names if n not in self.outputs]
            case [name, "=", kind, *sources]:
                gate = Gate.registry.get(kind.upper())
                if gate is None:
                    raise NetlistError(f"unknown gate type {kind!r}")
                self.add(gate(name, sources))
            case _:
                raise NetlistError(f"cannot parse {' '.join(words)!r}")

    # -- structure ---------------------------------------------------------

    def undriven(self) -> list[str]:
        used = {s for node in self.nodes.values() for s in node.sources}
        return sorted((used | set(self.outputs)) - self.nodes.keys())

    def find_cycle(self) -> list[str] | None:
        state: dict[str, str] = {}
        path: list[str] = []

        def visit(name: str) -> list[str] | None:
            if state.get(name) == "done" or name not in self.nodes:
                return None
            if state.get(name) == "active":
                return path[path.index(name):] + [name]
            state[name] = "active"
            path.append(name)
            for source in self.nodes[name].sources:
                if cycle := visit(source):
                    return cycle
            path.pop()
            state[name] = "done"
            return None

        return next(filter(None, map(visit, self.nodes)), None)

    @cached_property
    def order(self) -> list[Node]:
        """Nodes sorted so that every node follows its sources (acyclic only)."""
        seen: set[str] = set()
        result: list[Node] = []

        def visit(name: str) -> None:
            if name in seen:
                return
            seen.add(name)
            for source in self.nodes[name].sources:
                visit(source)
            result.append(self.nodes[name])

        for name in self.nodes:
            visit(name)
        return result

    def critical_path(self) -> tuple[int, list[str]]:
        best: dict[str, tuple[int, list[str]]] = {}
        for node in self.order:
            length, path = max((best[s] for s in node.sources),
                               key=lambda item: item[0], default=(0, []))
            best[node.name] = (length + node.delay, path + [node.name])
        return max((best[o] for o in self.outputs), key=lambda item: item[0])

    def unused(self) -> list[str]:
        live: set[str] = set()
        stack = list(self.outputs)
        while stack:
            name = stack.pop()
            if name not in live:
                live.add(name)
                stack.extend(self.nodes[name].sources)
        return [name for name in self.nodes if name not in live]

    def duplicates(self) -> Iterator[tuple[str, str]]:
        first: dict[tuple, str] = {}
        canonical: dict[str, str] = {}
        for node in self.order:
            if isinstance(node, Input):
                continue
            sources = [canonical.get(s, s) for s in node.sources]
            key = type(node)(node.name, sources).signature
            original = first.setdefault(key, node.name)
            if original != node.name:
                canonical[node.name] = original
                yield node.name, original

    # -- behaviour ---------------------------------------------------------

    def simulate(self) -> Iterator[tuple[tuple[bool, ...], dict[str, bool]]]:
        inputs = [n for n in self.nodes.values() if isinstance(n, Input)]
        for row in product((False, True), repeat=len(inputs)):
            values = {node.name: bit for node, bit in zip(inputs, row)}
            for node in self.order:
                if node.name not in values:
                    values[node.name] = node.evaluate([values[s] for s in node.sources])
            yield row, values


def bits(values) -> str:
    return " ".join("1" if v else "0" for v in values)


def analyse(circuit: Circuit) -> Iterator[str]:
    yield from (f"error: {message}" for message in circuit.errors)
    if not circuit.outputs:
        yield "error: no outputs declared"
        return
    if missing := circuit.undriven():
        yield f"error: nothing drives {', '.join(missing)}"
        return
    if cycle := circuit.find_cycle():
        yield f"error: feedback loop {' <- '.join(cycle)}"
        return

    inputs = [n.name for n in circuit.nodes.values() if isinstance(n, Input)]
    gates = len(circuit.nodes) - len(inputs)
    yield f"{len(inputs)} inputs, {gates} gates, {len(circuit.outputs)} outputs"
    depth, path = circuit.critical_path()
    yield f"delay {depth} along {' -> '.join(path)}"
    if unused := circuit.unused():
        yield f"unused: {', '.join(unused)}"
    for copy_name, original in circuit.duplicates():
        yield f"{copy_name} duplicates {original}"

    if len(inputs) > EVAL_LIMIT:
        yield f"too many inputs to simulate (limit {EVAL_LIMIT})"
        return
    rows = list(circuit.simulate())
    for node in circuit.order:
        if not isinstance(node, Input):
            seen = {values[node.name] for _, values in rows}
            if len(seen) == 1:
                yield f"{node.name} is constant {int(seen.pop())}"
    if len(inputs) <= TABLE_LIMIT:
        yield f"{' '.join(inputs)} | {' '.join(circuit.outputs)}"
        for row, values in rows:
            yield f"{bits(row)} | {bits(values[o] for o in circuit.outputs)}"
    else:
        for output in circuit.outputs:
            ones = sum(values[output] for _, values in rows)
            yield f"{output} is true for {ones} of {len(rows)} input rows"


def parse_netlist(text: str) -> list[Circuit]:
    circuits: list[Circuit] = []
    for number, line in enumerate(text.splitlines(), 1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        if words[0] == "circuit" and len(words) == 2:
            circuits.append(Circuit(words[1]))
            continue
        if not circuits:
            circuits.append(Circuit("main"))
        try:
            circuits[-1].parse_line(words)
        except NetlistError as error:
            circuits[-1].errors.append(f"line {number}: {error}")
    return circuits


def main() -> None:
    circuits = parse_netlist(sys.stdin.read())
    if not circuits:
        print("empty netlist")
    for circuit in circuits:
        print(f"== {circuit.name} ==")
        for line in analyse(circuit):
            print(line)


if __name__ == "__main__":
    main()
