"""The parts of a design as the parser delivers them."""

from dataclasses import dataclass, field

MAX_WIDTH = 64

INPUT, OUTPUT, WIRE, REG = "input", "output", "wire", "reg"


# ---- expressions ----

@dataclass
class Ref:
    """NAME, or LABEL.NAME if label is given."""
    label: str | None
    name: str


@dataclass
class Slice:
    ref: Ref
    high: int
    low: int


@dataclass
class Constant:
    value: int
    width: int


@dataclass
class Concat:
    parts: list


@dataclass
class Invert:
    operand: object


@dataclass
class Binary:
    operator: str
    left: object
    right: object


@dataclass
class Choice:
    condition: object
    if_true: object
    if_false: object


def children(expr):
    """The expressions directly inside expr."""
    if isinstance(expr, Slice):
        return [expr.ref]
    if isinstance(expr, Concat):
        return expr.parts
    if isinstance(expr, Invert):
        return [expr.operand]
    if isinstance(expr, Binary):
        return [expr.left, expr.right]
    if isinstance(expr, Choice):
        return [expr.condition, expr.if_true, expr.if_false]
    return []


def references(expr):
    """All Refs in an expression."""
    found = []
    pending = [expr]
    while pending:
        node = pending.pop()
        if isinstance(node, Ref):
            found.append(node)
        else:
            pending.extend(children(node))
    return found


# ---- modules ----

@dataclass
class Signal:
    line: int
    kind: str
    name: str
    width: int
    expr: object = None  # None for an input
    start: int = 0       # of a reg


@dataclass
class Part:
    line: int
    label: str
    module_name: str
    inputs: list            # pairs (input name, expression)
    module: object = None   # the Module, found when the rules are checked

    @property
    def name(self):
        return self.label


@dataclass
class Module:
    line: int
    name: str
    end_line: int = 0
    items: list = field(default_factory=list)  # Signals and Parts in order of lines
    names: dict = field(default_factory=dict)  # name -> first item with it

    def add(self, item):
        self.items.append(item)
        self.names.setdefault(item.name, item)

    def signals(self, kind):
        return [item for item in self.items if isinstance(item, Signal) and item.kind == kind]

    @property
    def inputs(self):
        return self.signals(INPUT)

    @property
    def outputs(self):
        return self.signals(OUTPUT)

    @property
    def regs(self):
        return self.signals(REG)

    @property
    def parts(self):
        return [item for item in self.items if isinstance(item, Part)]
