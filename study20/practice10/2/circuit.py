"""Linear circuit analyser using modified nodal analysis.

Netlist lines ('#' or ';' starts a comment); node "0" is ground:

    title TEXT
    R|C|L NAME N1 N2 VALUE
    V|I NAME N+ N- AMPLITUDE [PHASE_DEG]
    E|G NAME N+ N- CTRL+ CTRL- GAIN        (VCVS / VCCS)
    remove NAME

Analysis lines, run against the netlist as it stands at that point:

    list
    dc
    ac FREQ
    sweep FSTART FSTOP POINTS NODE         (logarithmic, gain in dB)
    thevenin N1 N2 [FREQ]

A current source drives current from N+ through itself to N-.
Values accept the suffixes p n u m k meg g, e.g. 4.7k or 100n.
"""

from __future__ import annotations

import cmath
import math
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, replace
from typing import ClassVar

GROUND = "0"
SUFFIXES = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "": 1.0,
            "k": 1e3, "meg": 1e6, "g": 1e9}
VALUE_RE = re.compile(r"([+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)(meg|[pnumkg])?")


class CircuitError(Exception):
    pass


def parse_value(text: str) -> float:
    match = VALUE_RE.fullmatch(text.lower())
    if not match:
        raise CircuitError(f"bad value '{text}'")
    return float(match[1]) * SUFFIXES[match[2] or ""]


@dataclass(frozen=True)
class Element:
    """Base class. Subclasses add their own stamp into the MNA system."""

    name: str
    pos: str
    neg: str
    needs_branch: ClassVar[bool] = False

    @property
    def nodes(self) -> tuple[str, ...]:
        return (self.pos, self.neg)

    def stamp(self, system: System, omega: float) -> None:
        raise NotImplementedError

    def current(self, solution: Solution) -> complex:
        raise NotImplementedError


@dataclass(frozen=True)
class Passive(Element):
    value: float = 0.0

    def admittance(self, omega: float) -> complex:
        raise NotImplementedError

    def stamp(self, system: System, omega: float) -> None:
        system.conductance(self.pos, self.neg, self.admittance(omega))

    def current(self, solution: Solution) -> complex:
        return solution.voltage(self.pos, self.neg) * self.admittance(solution.omega)


@dataclass(frozen=True)
class Resistor(Passive):
    def admittance(self, omega: float) -> complex:
        return 1 / self.value


@dataclass(frozen=True)
class Capacitor(Passive):
    def admittance(self, omega: float) -> complex:
        return 1j * omega * self.value


@dataclass(frozen=True)
class Inductor(Passive):
    """Kept as a branch unknown so that it is a clean short at DC."""

    needs_branch: ClassVar[bool] = True

    def stamp(self, system: System, omega: float) -> None:
        row = system.branch(self.name, self.pos, self.neg)
        system.matrix[row][row] -= 1j * omega * self.value

    def current(self, solution: Solution) -> complex:
        return solution.branches[self.name]


@dataclass(frozen=True)
class VoltageSource(Element):
    value: complex = 0j
    needs_branch: ClassVar[bool] = True

    def stamp(self, system: System, omega: float) -> None:
        row = system.branch(self.name, self.pos, self.neg)
        system.rhs[row] += self.value

    def current(self, solution: Solution) -> complex:
        return solution.branches[self.name]


@dataclass(frozen=True)
class CurrentSource(Element):
    value: complex = 0j

    def stamp(self, system: System, omega: float) -> None:
        system.inject(self.pos, -self.value)
        system.inject(self.neg, self.value)

    def current(self, solution: Solution) -> complex:
        return self.value


@dataclass(frozen=True)
class Controlled(Element):
    ctrl_pos: str = GROUND
    ctrl_neg: str = GROUND
    gain: float = 0.0

    @property
    def nodes(self) -> tuple[str, ...]:
        return (self.pos, self.neg, self.ctrl_pos, self.ctrl_neg)


@dataclass(frozen=True)
class Vcvs(Controlled):
    needs_branch: ClassVar[bool] = True

    def stamp(self, system: System, omega: float) -> None:
        row = system.branch(self.name, self.pos, self.neg)
        system.add(row, system.index.get(self.ctrl_pos), -self.gain)
        system.add(row, system.index.get(self.ctrl_neg), self.gain)

    def current(self, solution: Solution) -> complex:
        return solution.branches[self.name]


@dataclass(frozen=True)
class Vccs(Controlled):
    def stamp(self, system: System, omega: float) -> None:
        for node, sign in ((self.pos, 1), (self.neg, -1)):
            row = system.index.get(node)
            system.add(row, system.index.get(self.ctrl_pos), sign * self.gain)
            system.add(row, system.index.get(self.ctrl_neg), -sign * self.gain)

    def current(self, solution: Solution) -> complex:
        return self.gain * solution.voltage(self.ctrl_pos, self.ctrl_neg)


class System:
    """The matrix equation A x = b. Ground has no row (index lookup is None)."""

    def __init__(self, elements: list[Element]) -> None:
        nodes = sorted({n for e in elements for n in e.nodes} - {GROUND})
        self.index = {node: i for i, node in enumerate(nodes)}
        branches = [e.name for e in elements if e.needs_branch]
        self.branch_index = {name: len(nodes) + i for i, name in enumerate(branches)}
        size = len(nodes) + len(branches)
        self.matrix = [[0j] * size for _ in range(size)]
        self.rhs = [0j] * size

    def add(self, row: int | None, col: int | None, value: complex) -> None:
        if row is not None and col is not None:
            self.matrix[row][col] += value

    def inject(self, node: str, current: complex) -> None:
        if node in self.index:
            self.rhs[self.index[node]] += current

    def conductance(self, a: str, b: str, y: complex) -> None:
        i, j = self.index.get(a), self.index.get(b)
        self.add(i, i, y)
        self.add(j, j, y)
        self.add(i, j, -y)
        self.add(j, i, -y)

    def branch(self, name: str, pos: str, neg: str) -> int:
        row = self.branch_index[name]
        for node, sign in ((pos, 1), (neg, -1)):
            col = self.index.get(node)
            self.add(row, col, sign)
            self.add(col, row, sign)
        return row

    def solve(self) -> list[complex]:
        """Gaussian elimination with partial pivoting."""
        rows = [[*row, b] for row, b in zip(self.matrix, self.rhs)]
        size = len(rows)
        for col in range(size):
            pivot = max(range(col, size), key=lambda r: abs(rows[r][col]))
            if abs(rows[pivot][col]) < 1e-12:
                raise CircuitError("circuit has no unique solution (check loops and floating nodes)")
            rows[col], rows[pivot] = rows[pivot], rows[col]
            for r in range(col + 1, size):
                factor = rows[r][col] / rows[col][col]
                if factor:
                    rows[r] = [a - factor * p for a, p in zip(rows[r], rows[col])]
        x = [0j] * size
        for r in reversed(range(size)):
            known = sum(rows[r][c] * x[c] for c in range(r + 1, size))
            x[r] = (rows[r][size] - known) / rows[r][r]
        return x


@dataclass
class Solution:
    omega: float
    nodes: dict[str, complex]
    branches: dict[str, complex]

    def voltage(self, a: str, b: str = GROUND) -> complex:
        return self.nodes.get(a, 0j) - self.nodes.get(b, 0j)


def check_connected(elements: list[Element]) -> None:
    graph: defaultdict[str, set[str]] = defaultdict(set)
    for element in elements:
        graph[element.pos].add(element.neg)
        graph[element.neg].add(element.pos)
        for node in element.nodes:
            graph.setdefault(node, set())
    if GROUND not in graph:
        raise CircuitError("no ground node '0'")
    seen, stack = {GROUND}, [GROUND]
    while stack:
        for neighbour in graph[stack.pop()] - seen:
            seen.add(neighbour)
            stack.append(neighbour)
    floating = sorted(set(graph) - seen)
    if floating:
        raise CircuitError(f"nodes not connected to ground: {', '.join(floating)}")


def solve(elements: list[Element], freq: float) -> Solution:
    if not elements:
        raise CircuitError("the netlist is empty")
    check_connected(elements)
    omega = 2 * math.pi * freq
    system = System(elements)
    for element in elements:
        element.stamp(system, omega)
    x = system.solve()
    return Solution(
        omega,
        {node: x[i] for node, i in system.index.items()},
        {name: x[i] for name, i in system.branch_index.items()},
    )


def phasor(z: complex, unit: str, ac: bool) -> str:
    if not ac:
        return f"{z.real + 0.0:11.5g} {unit}"
    magnitude, angle = cmath.polar(z)
    degrees = math.degrees(angle) if magnitude > 1e-12 else 0.0
    return f"{magnitude:11.5g} {unit} @ {round(degrees, 2) + 0.0:8.2f} deg"


class Analyser:
    KINDS = {"R": Resistor, "C": Capacitor, "L": Inductor}
    SOURCES = {"V": VoltageSource, "I": CurrentSource}
    DEPENDENT = {"E": Vcvs, "G": Vccs}

    def __init__(self) -> None:
        self.elements: dict[str, Element] = {}

    def run(self, words: list[str]) -> None:
        command, args = words[0], words[1:]
        if command.upper() in {*self.KINDS, *self.SOURCES, *self.DEPENDENT}:
            self.add_element(command.upper(), args)
            return
        handler = getattr(self, f"do_{command.lower()}", None)
        if handler is None:
            raise CircuitError(f"unknown command '{command}'")
        handler(args)

    def add_element(self, kind: str, args: list[str]) -> None:
        expected = {"R": (4,), "C": (4,), "L": (4,), "V": (4, 5), "I": (4, 5),
                    "E": (6,), "G": (6,)}[kind]
        if len(args) not in expected:
            raise CircuitError(f"wrong number of fields for {kind}")
        name, pos, neg = args[:3]
        if name in self.elements:
            raise CircuitError(f"duplicate element '{name}'")
        if pos == neg:
            raise CircuitError(f"'{name}' has both ends on node {pos}")
        element: Element
        if kind in self.KINDS:
            value = parse_value(args[3])
            if value <= 0:
                raise CircuitError(f"{name}: value must be positive")
            element = self.KINDS[kind](name, pos, neg, value)
        elif kind in self.SOURCES:
            phase = parse_value(args[4]) if len(args) == 5 else 0.0
            value = cmath.rect(parse_value(args[3]), math.radians(phase))
            element = self.SOURCES[kind](name, pos, neg, value)
        else:
            element = self.DEPENDENT[kind](name, pos, neg, args[3], args[4], parse_value(args[5]))
        self.elements[name] = element

    def do_title(self, args: list[str]) -> None:
        print(f"== {' '.join(args)} ==")

    def do_remove(self, args: list[str]) -> None:
        if len(args) != 1 or args[0] not in self.elements:
            raise CircuitError("remove needs the name of an existing element")
        del self.elements[args[0]]
        print(f"removed {args[0]}")

    def do_list(self, args: list[str]) -> None:
        print(f"netlist ({len(self.elements)} elements):")
        for e in self.elements.values():
            print(f"  {type(e).__name__:<13} {e.name:<5} {' '.join(e.nodes)}")

    def do_dc(self, args: list[str]) -> None:
        if args:
            raise CircuitError("dc takes no arguments")
        self.report(0.0)

    def do_ac(self, args: list[str]) -> None:
        if len(args) != 1 or (freq := parse_value(args[0])) <= 0:
            raise CircuitError("ac needs one positive frequency")
        self.report(freq)

    def report(self, freq: float) -> None:
        elements = list(self.elements.values())
        solution = solve(elements, freq)
        ac = freq > 0
        print(f"AC analysis at {freq:g} Hz" if ac else "DC operating point")
        for node, v in solution.nodes.items():
            print(f"  V({node:<4}) = {phasor(v, 'V', ac)}")
        total = 0.0
        for e in elements:
            current = e.current(solution)
            # Average power absorbed; AC amplitudes are peak values.
            power = (solution.voltage(e.pos, e.neg) * current.conjugate()).real
            power *= 0.5 if ac else 1.0
            total += power
            shown = 0.0 if abs(power) < 1e-12 else power
            print(f"  I({e.name:<4}) = {phasor(current, 'A', ac)}   P = {shown:10.4g} W")
        print(f"  power balance: {'ok' if abs(total) < 1e-9 else f'off by {total:g} W'}")

    def do_sweep(self, args: list[str]) -> None:
        if len(args) != 4 or not args[2].isdecimal():
            raise CircuitError("usage: sweep FSTART FSTOP POINTS NODE")
        start, stop = parse_value(args[0]), parse_value(args[1])
        points, node = int(args[2]), args[3]
        if not (0 < start < stop and 2 <= points <= 50):
            raise CircuitError("sweep needs 0 < FSTART < FSTOP and 2..50 points")
        elements = list(self.elements.values())
        if node not in {n for e in elements for n in e.nodes}:
            raise CircuitError(f"unknown node '{node}'")
        inputs = [abs(e.value) for e in elements if isinstance(e, VoltageSource)]
        if len(inputs) != 1 or inputs[0] == 0:
            raise CircuitError("sweep needs exactly one non-zero voltage source")
        print(f"sweep of V({node}) relative to the source")
        for i in range(points):
            freq = start * (stop / start) ** (i / (points - 1))
            out = solve(elements, freq).voltage(node) / inputs[0]
            gain = 20 * math.log10(abs(out)) if abs(out) > 0 else -math.inf
            bar = "#" * max(0, round((gain + 60) / 2))
            print(f"  {freq:10.4g} Hz {gain:8.2f} dB {math.degrees(cmath.phase(out)):8.2f} deg {bar}")

    def do_thevenin(self, args: list[str]) -> None:
        if len(args) not in (2, 3):
            raise CircuitError("usage: thevenin N1 N2 [FREQ]")
        a, b = args[:2]
        freq = parse_value(args[2]) if len(args) == 3 else 0.0
        elements = list(self.elements.values())
        known = {n for e in elements for n in e.nodes}
        if a == b or not {a, b} <= known:
            raise CircuitError("thevenin needs two different existing nodes")
        v_open = solve(elements, freq).voltage(a, b)
        # Zero the independent sources and drive the port with a unit current.
        dead = [replace(e, value=0j) if isinstance(e, (VoltageSource, CurrentSource)) else e
                for e in elements]
        probe = CurrentSource("_probe", b, a, 1 + 0j)
        z = solve([*dead, probe], freq).voltage(a, b)
        ac = freq > 0
        print(f"Thevenin equivalent between {a} and {b}" + (f" at {freq:g} Hz" if ac else ""))
        print(f"  Voc = {phasor(v_open, 'V', ac)}")
        print(f"  Zth = {phasor(z, 'ohm', ac)}")
        if abs(z) > 1e-12:
            print(f"  Isc = {phasor(v_open / z, 'A', ac)}")
            if not ac and z.real > 0:
                print(f"  max load power = {v_open.real ** 2 / (4 * z.real):.5g} W")


def main() -> None:
    analyser = Analyser()
    for number, raw in enumerate(sys.stdin, start=1):
        words = re.split(r"[#;]", raw, maxsplit=1)[0].split()
        if not words:
            continue
        try:
            analyser.run(words)
        except CircuitError as exc:
            print(f"line {number}: {exc}")
        except (OverflowError, ZeroDivisionError):
            print(f"line {number}: numeric range error")


if __name__ == "__main__":
    main()
