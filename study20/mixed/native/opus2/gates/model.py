"""The parts of a design as they stand in the file."""

INPUT = "input"
OUTPUT = "output"
WIRE = "wire"
REG = "reg"

MAX_WIDTH = 64

# Kinds of expressions; two-sided operators have their own symbol as kind.
SIGNAL = "signal"        # name, or label.name
SLICE = "slice"          # bits high..low of parts[0]
CONSTANT = "constant"    # value
CONCAT = "concat"        # parts, the highest first
INVERT = "invert"        # parts[0]
CHOOSE = "choose"        # parts[0] ? parts[1] : parts[2]
COMPARISONS = ["==", "!=", "<", "<=", ">", ">="]


class Expr:
    def __init__(self, kind: str, parts: list["Expr"]) -> None:
        self.kind = kind
        self.parts = parts
        self.label = ""  # empty for a signal of the same module
        self.name = ""
        self.high = 0
        self.low = 0
        self.value = 0
        self.width = 0  # known after the rules are checked, for constants at once


class Signal:
    def __init__(self, kind: str, name: str, width: int, line: int) -> None:
        self.kind = kind
        self.name = name
        self.width = width
        self.line = line
        self.start = 0
        self.expr = Expr(CONSTANT, [])  # not used for inputs


class Connection:
    """The value for one input of a part."""

    def __init__(self, name: str, expr: Expr) -> None:
        self.name = name
        self.expr = expr


class Part:
    def __init__(self, label: str, module: str, connections: list[Connection], line: int) -> None:
        self.label = label
        self.module = module
        self.connections = connections
        self.line = line


class Module:
    def __init__(self, name: str, line: int) -> None:
        self.name = name
        self.line = line
        self.signals: list[Signal] = []
        self.parts: list[Part] = []

    def of_kind(self, kind: str) -> list[Signal]:
        return [signal for signal in self.signals if signal.kind == kind]


class Design:
    def __init__(self) -> None:
        self.modules: list[Module] = []
        self.by_name: dict[str, Module] = {}  # the first one of each name

    def add(self, module: Module) -> None:
        self.modules.append(module)
        if module.name not in self.by_name:
            self.by_name[module.name] = module


def signals_in(expr: Expr) -> list[str]:
    """All signals named in an expression, as NAME or LABEL.NAME."""
    if expr.kind == SIGNAL:
        if expr.label == "":
            return [expr.name]
        return [expr.label + "." + expr.name]
    names: list[str] = []
    for part in expr.parts:
        names += signals_in(part)
    return names
