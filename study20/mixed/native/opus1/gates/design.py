"""The parts of a design as they are written in the file.

An expression is a list of operations in postfix order: each one takes its operands from a
stack and leaves its result there.
"""

# Kinds of operations
SIGNAL = "signal"  # label (or "") and name
CONST = "const"    # value and width
SLICE = "slice"    # high and low
JOIN = "join"      # joins two values
NOT = "~"
CHOOSE = "?"
# The two-sided operators have their symbol as kind.
COMPARISONS = ["==", "!=", "<", "<=", ">", ">="]

# Kinds of signals
INPUT = "input"
OUTPUT = "output"
WIRE = "wire"
REG = "reg"


class Op:
    """One operation; the meaning of first and second depends on the kind."""

    def __init__(self, kind: str, first: int, second: int, label: str, name: str) -> None:
        self.kind = kind
        self.first = first
        self.second = second
        self.label = label
        self.name = name


def plain_op(kind: str) -> Op:
    return Op(kind, 0, 0, "", "")


class Signal:
    def __init__(self, kind: str, name: str, width: int, start: int, expr: list[Op],
                 line: int) -> None:
        self.kind = kind
        self.name = name
        self.width = width
        self.start = start
        self.expr = expr
        self.line = line


class Connection:
    """The value that a part gets for one of its inputs."""

    def __init__(self, name: str, expr: list[Op]) -> None:
        self.name = name
        self.expr = expr


class Part:
    def __init__(self, label: str, module_name: str, connections: list[Connection],
                 line: int) -> None:
        self.label = label
        self.module_name = module_name
        self.connections = connections
        self.line = line


class Module:
    def __init__(self, name: str, line: int) -> None:
        self.name = name
        self.line = line
        self.signals: list[Signal] = []
        self.parts: list[Part] = []
        # Of things with the same name only the first one is found here.
        self.signal_named: dict[str, Signal] = {}
        self.part_named: dict[str, Part] = {}
        self.repeated_lines: list[int] = []

    def is_new(self, name: str, line: int) -> bool:
        if name in self.signal_named or name in self.part_named:
            self.repeated_lines.append(line)
            return False
        return True

    def add_signal(self, signal: Signal) -> None:
        self.signals.append(signal)
        if self.is_new(signal.name, signal.line):
            self.signal_named[signal.name] = signal

    def add_part(self, part: Part) -> None:
        self.parts.append(part)
        if self.is_new(part.label, part.line):
            self.part_named[part.label] = part

    def of_kind(self, kind: str) -> list[Signal]:
        return [s for s in self.signals if s.kind == kind]
