"""What a design consists of: modules, signals, parts and expressions."""
from dataclasses import dataclass, field

MAX_WIDTH = 64
INPUT, OUTPUT, WIRE, REG = "input", "output", "wire", "reg"


# Expressions. The width of a node is set when the rules are checked, except
# for constants, which know it from the start.

@dataclass
class Constant:
    value: int
    width: int


@dataclass
class Reference:
    """A signal of the module, or an output of its part `label`, or bits of it."""
    label: str | None
    name: str
    bits: tuple[int, int] | None = None     # highest and lowest
    width: int = 0

    @property
    def path(self):
        return self.name if self.label is None else f"{self.label}.{self.name}"


@dataclass
class Join:
    items: list
    width: int = 0


@dataclass
class Invert:
    operand: object
    width: int = 0


@dataclass
class Binary:
    operator: str
    left: object
    right: object
    width: int = 0


@dataclass
class Choice:
    condition: object
    if_one: object
    if_zero: object
    width: int = 0


COMPARISONS = {"==", "!=", "<", "<=", ">", ">="}


def children(node):
    """The expressions that a node is made of."""
    match node:
        case Join():
            return node.items
        case Invert():
            return [node.operand]
        case Binary():
            return [node.left, node.right]
        case Choice():
            return [node.condition, node.if_one, node.if_zero]
    return []


def references(expression):
    """The paths of all signals named in an expression."""
    found = set()
    waiting = [expression]
    while waiting:
        node = waiting.pop()
        if isinstance(node, Reference):
            found.add(node.path)
        waiting.extend(children(node))
    return found


# Modules

@dataclass
class Signal:
    kind: str
    name: str
    width: int
    line: int
    value: object = None      # the expression; None for an input
    start: int = 0            # only for a reg


@dataclass
class Part:
    label: str
    module_name: str
    inputs: list              # pairs of name and expression
    line: int
    module: object = None     # the Module, set when the rules are checked


@dataclass
class Module:
    name: str
    line: int
    signals: list = field(default_factory=list)
    parts: list = field(default_factory=list)

    def of_kind(self, kind):
        return [s for s in self.signals if s.kind == kind]

    @property
    def inputs(self):
        return self.of_kind(INPUT)

    @property
    def outputs(self):
        return self.of_kind(OUTPUT)
