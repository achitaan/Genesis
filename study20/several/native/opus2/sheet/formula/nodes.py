"""The parts of a parsed formula."""

from places import Area
from values import Value


class Node:
    """Any expression."""


class Literal(Node):
    """A number, a text, TRUE or FALSE."""

    def __init__(self, value: Value) -> None:
        self.value = value


class Reference(Node):
    """A reference to a cell or an area."""

    def __init__(self, area: Area) -> None:
        self.area = area


class LostReference(Node):
    """`#REF!` in place of a reference."""


class Negation(Node):
    """One or more minus signs before an operand."""

    def __init__(self, count: int, operand: Node) -> None:
        self.count = count
        self.operand = operand


class Chain(Node):
    """Operands joined by operators of one binding strength, left to right.

    operators[i] stands between operands[i] and operands[i + 1].
    """

    def __init__(self, operands: list[Node], operators: list[str]) -> None:
        self.operands = operands
        self.operators = operators


class Call(Node):
    """A function with its arguments."""

    def __init__(self, name: str, arguments: list[Node]) -> None:
        self.name = name
        self.arguments = arguments


class Formula:
    """A whole formula: its expression and every area that is written in it."""

    def __init__(self, root: Node, areas: list[Area]) -> None:
        self.root = root
        self.areas = areas
