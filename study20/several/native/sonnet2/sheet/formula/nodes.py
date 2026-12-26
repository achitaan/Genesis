"""The syntax tree of a formula."""
from address import Area, Cell
from values import Value, empty_value

CONSTANT = "constant"
REFERENCE = "reference"
BROKEN = "broken"
NEGATE = "negate"
BINARY = "binary"
CALL = "call"


class Node:
    """One node; `name` is the operator of BINARY and the function of CALL."""

    def __init__(self, kind: str, name: str, value: Value, area: Area,
                 args: list["Node"]):
        self.kind = kind
        self.name = name
        self.value = value
        self.area = area
        self.args = args


def no_area() -> Area:
    return Area(Cell(1, 1), Cell(1, 1))


def constant(value: Value) -> Node:
    return Node(CONSTANT, "", value, no_area(), [])


def reference(area: Area) -> Node:
    return Node(REFERENCE, "", empty_value(), area, [])


def broken_reference() -> Node:
    return Node(BROKEN, "", empty_value(), no_area(), [])


def negate(operand: Node) -> Node:
    return Node(NEGATE, "", empty_value(), no_area(), [operand])


def binary(operator: str, left: Node, right: Node) -> Node:
    return Node(BINARY, operator, empty_value(), no_area(), [left, right])


def call(function: str, args: list[Node]) -> Node:
    return Node(CALL, function, empty_value(), no_area(), args)


def referenced_areas(node: Node, found: list[Area]) -> None:
    """Appends every area written anywhere in the tree."""
    if node.kind == REFERENCE:
        found.append(node.area)
    for arg in node.args:
        referenced_areas(arg, found)
