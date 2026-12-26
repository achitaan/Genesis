"""Exact analysis of direct-current circuits by the modified nodal method.

The netlist has one part per line, in the style of old circuit simulators:

    R1 a b 4k7        resistor between nodes a and b, 4700 ohm
    V1 a 0 12         voltage source, a is the positive end
    I1 0 b 20m        current source, pushes current from node 0 into b
    .title TEXT       start a new circuit
    .thevenin a b     equivalent source and resistance seen between two nodes
    .sweep V1 0 10 5  solve again for the values 0, 5 and 10
    .solve            print voltages, currents and power

Node 0 is ground. All arithmetic is done with fractions, so that Kirchhoff's
laws hold exactly and only the printed values are rounded.
"""

import re
import sys
from fractions import Fraction
from typing import Dict, List, NamedTuple, Sequence, TextIO, Tuple

PREFIX = {"G": 9, "M": 6, "k": 3, "": 0, "m": -3, "u": -6, "n": -9}
VALUE = re.compile(r"""
    (?P<sign>[-+]?)
    (?P<whole>\d+)
    (?: \.(?P<decimals>\d+) )?
    (?P<prefix>[GMkmun]?)
    (?P<more>\d*)               # as in 4k7
    """, re.VERBOSE)
GROUND = "0"
UNITS = {"R": "ohm", "V": "V", "I": "A"}


class CircuitError(Exception):
    """The netlist or a request does not make sense."""


class Part(NamedTuple):
    name: str
    plus: str
    minus: str
    value: Fraction

    @property
    def kind(self) -> str:
        return self.name[0]


class Solution(NamedTuple):
    voltage: Dict[str, Fraction]
    current: Dict[str, Fraction]


def parse_value(text: str) -> Fraction:
    match = VALUE.fullmatch(text)
    if match is None:
        raise CircuitError(f"cannot read the value {text!r}")
    decimals, more = match["decimals"] or "", match["more"]
    if more:
        if decimals or not match["prefix"]:
            raise CircuitError(f"cannot read the value {text!r}")
        decimals = more
    amount = Fraction(int(match["whole"] + decimals), 10 ** len(decimals))
    amount *= Fraction(10) ** PREFIX[match["prefix"]]
    return -amount if match["sign"] == "-" else amount


def show(value: Fraction, unit: str) -> str:
    """Write a value with a metric prefix and about four figures."""
    if value == 0:
        return f"0 {unit}"
    size = abs(value)
    for prefix, power in PREFIX.items():
        scale = Fraction(10) ** power
        if size >= scale:
            break
    scaled = value / scale
    digits = 3 if abs(scaled) < 10 else 2 if abs(scaled) < 100 else 1
    text = f"{float(scaled):.{digits}f}".rstrip("0").rstrip(".")
    return f"{text} {prefix}{unit}"


def solve_linear(matrix: List[List[Fraction]], right: List[Fraction]) -> List[Fraction]:
    """Gauss-Jordan elimination; raises ZeroDivisionError on a singular matrix."""
    size = len(matrix)
    rows = [row + [value] for row, value in zip(matrix, right)]
    for k in range(size):
        pivot = next((i for i in range(k, size) if rows[i][k]), None)
        if pivot is None:
            raise ZeroDivisionError(f"no pivot in column {k}")
        rows[k], rows[pivot] = rows[pivot], rows[k]
        factor = rows[k][k]
        rows[k] = [value / factor for value in rows[k]]
        for i in range(size):
            if i != k and rows[i][k]:
                factor = rows[i][k]
                rows[i] = [a - factor * b for a, b in zip(rows[i], rows[k])]
    return [row[-1] for row in rows]


class Circuit:
    def __init__(self, title: str) -> None:
        self.title = title
        self.parts: Dict[str, Part] = {}

    def add(self, words: Sequence[str]) -> None:
        if len(words) != 4:
            raise CircuitError("a part needs a name, two nodes and a value")
        name, plus, minus, text = words
        if name in self.parts:
            raise CircuitError(f"{name} is already in the circuit")
        value = parse_value(text)
        if name[0] == "R" and value < 0:
            raise CircuitError(f"{name} has a negative resistance")
        if plus == minus:
            raise CircuitError(f"both ends of {name} are on node {plus}")
        self.parts[name] = Part(name, plus, minus, value)

    def nodes(self) -> List[str]:
        """All nodes but ground, in the order in which they first appear."""
        seen: Dict[str, None] = {}
        for part in self.parts.values():
            seen.setdefault(part.plus)
            seen.setdefault(part.minus)
        seen.pop(GROUND, None)
        return list(seen)

    def floating(self) -> List[str]:
        """Nodes with no path to ground through resistors or voltage sources."""
        reached = {GROUND}
        links = [(p.plus, p.minus) for p in self.parts.values() if p.kind != "I"]
        growing = True
        while growing:
            growing = False
            for a, b in links:
                if (a in reached) != (b in reached):
                    reached |= {a, b}
                    growing = True
        return [node for node in self.nodes() if node not in reached]

    def solve(self) -> Solution:
        if not self.parts:
            raise CircuitError("the circuit is empty")
        lost = self.floating()
        if lost:
            raise CircuitError("no path to ground from " + ", ".join(lost))

        nodes = self.nodes()
        # A voltage source, and a resistor of zero ohm, has its current as an
        # extra unknown.
        stiff = [p for p in self.parts.values()
                 if p.kind == "V" or (p.kind == "R" and p.value == 0)]
        size = len(nodes) + len(stiff)
        index = {node: i for i, node in enumerate(nodes)}
        matrix = [[Fraction(0)] * size for _ in range(size)]
        right = [Fraction(0)] * size

        def stamp(row_node: str, column: int, amount: Fraction) -> None:
            if row_node != GROUND:
                matrix[index[row_node]][column] += amount

        for part in self.parts.values():
            if part.kind == "R" and part.value:
                conductance = 1 / part.value
                for a, b in ((part.plus, part.minus), (part.minus, part.plus)):
                    if a != GROUND:
                        stamp(a, index[a], conductance)
                        stamp(b, index[a], -conductance)
            elif part.kind == "I":
                if part.plus != GROUND:
                    right[index[part.plus]] -= part.value
                if part.minus != GROUND:
                    right[index[part.minus]] += part.value
        for offset, part in enumerate(stiff, start=len(nodes)):
            for node, sign in ((part.plus, Fraction(1)), (part.minus, Fraction(-1))):
                stamp(node, offset, sign)
                if node != GROUND:
                    matrix[offset][index[node]] += sign
            right[offset] = part.value if part.kind == "V" else Fraction(0)

        try:
            answer = solve_linear(matrix, right)
        except ZeroDivisionError:
            raise CircuitError("voltage sources or wires form a loop") from None

        voltage = {GROUND: Fraction(0), **dict(zip(nodes, answer))}
        current: Dict[str, Fraction] = {}
        for part in self.parts.values():
            if part.kind == "R" and part.value:
                current[part.name] = (voltage[part.plus] - voltage[part.minus]) / part.value
            elif part.kind == "I":
                current[part.name] = part.value
        for part, amount in zip(stiff, answer[len(nodes):]):
            current[part.name] = amount
        return Solution(voltage, current)

    def with_value(self, name: str, value: Fraction) -> "Circuit":
        changed = Circuit(self.title)
        changed.parts = dict(self.parts)
        changed.parts[name] = self.parts[name]._replace(value=value)
        return changed

    def thevenin(self, a: str, b: str) -> Tuple[Fraction, Fraction]:
        """Open-circuit voltage, and the resistance with all sources dead."""
        known = {GROUND, *self.nodes()}
        for node in (a, b):
            if node not in known:
                raise CircuitError(f"there is no node {node}")
        if a == b:
            raise CircuitError("the two nodes must differ")
        solution = self.solve()
        dead = Circuit(self.title)
        dead.parts = {name: part if part.kind == "R" else part._replace(value=Fraction(0))
                      for name, part in self.parts.items()}
        dead.parts["Iprobe"] = Part("Iprobe", b, a, Fraction(1))
        probe = dead.solve()
        return (solution.voltage[a] - solution.voltage[b],
                probe.voltage[a] - probe.voltage[b])


class Session:
    def __init__(self, out: TextIO) -> None:
        self.out = out
        self.circuit = Circuit("untitled")
        self.errors = 0

    def write(self, text: str = "") -> None:
        print(text, file=self.out)

    def feed(self, line: str) -> None:
        words = line.split(";")[0].split()
        if not words:
            return
        head = words[0]
        if head == ".title":
            self.circuit = Circuit(" ".join(words[1:]) or "untitled")
            self.write(f"\n[{self.circuit.title}]")
        elif head == ".solve":
            self.solve()
        elif head == ".thevenin":
            self.thevenin(words[1:])
        elif head == ".sweep":
            self.sweep(words[1:])
        elif head[0] in UNITS:
            self.circuit.add(words)
        else:
            raise CircuitError(f"unknown part or command {head!r}")

    def solve(self) -> None:
        solution = self.circuit.solve()
        for node in sorted(solution.voltage):
            if node != GROUND:
                self.write(f"  V({node}) = {show(solution.voltage[node], 'V')}")
        used = made = Fraction(0)
        for part in self.circuit.parts.values():
            amount = solution.current[part.name]
            drop = solution.voltage[part.plus] - solution.voltage[part.minus]
            power = drop * amount
            if power > 0:
                used += power
            else:
                made -= power
            verb = "takes" if power >= 0 else "gives"
            self.write(f"  {part.name:<4} {show(part.value, UNITS[part.kind]):>10}  "
                       f"{show(amount, 'A'):>10}  {verb} {show(abs(power), 'W')}")
        balance = "balanced" if used == made else "NOT BALANCED"
        self.write(f"  power {show(used, 'W')}, {balance}")

    def thevenin(self, words: Sequence[str]) -> None:
        if len(words) != 2:
            raise CircuitError(".thevenin needs two nodes")
        volts, ohms = self.circuit.thevenin(*words)
        line = (f"  seen from {words[0]} and {words[1]}: {show(volts, 'V')} "
                f"behind {show(ohms, 'ohm')}")
        if ohms:
            line += f", at most {show(volts * volts / (4 * ohms), 'W')} into a load"
        self.write(line)

    def sweep(self, words: Sequence[str]) -> None:
        if len(words) != 4:
            raise CircuitError(".sweep needs a part, two limits and a step")
        name = words[0]
        if name not in self.circuit.parts:
            raise CircuitError(f"there is no part {name}")
        first, last, step = map(parse_value, words[1:])
        if step <= 0 or last < first:
            raise CircuitError("the sweep must go upwards")
        if name[0] == "R" and first < 0:
            raise CircuitError(f"{name} would have a negative resistance")
        nodes = sorted(self.circuit.nodes())
        self.write("  " + f"{name:>10}" + "".join(f"{'V(' + n + ')':>12}" for n in nodes))
        value = first
        while value <= last:
            solution = self.circuit.with_value(name, value).solve()
            cells = "".join(f"{show(solution.voltage[n], 'V'):>12}" for n in nodes)
            self.write("  " + f"{show(value, UNITS[name[0]]):>10}" + cells)
            value += step


def main() -> None:
    session = Session(sys.stdout)
    for number, line in enumerate(sys.stdin, start=1):
        try:
            session.feed(line.rstrip("\n"))
        except CircuitError as error:
            session.errors += 1
            session.write(f"  error in line {number}: {error}")
    session.write(f"\n{session.errors} error(s)")


if __name__ == "__main__":
    main()
