"""Evaluates one syntax tree, given the values of the cells it uses."""
from fractions import Fraction

from address import Area
from formula import nodes
from formula.nodes import Node
from functions import call_function
from operators import apply_binary, apply_negate
from values import Value, empty_value, error_value


class Evaluator:
    def __init__(self, values: dict[int, Value]):
        self.values = values

    def cell(self, key: int) -> Value:
        if key in self.values:
            return self.values[key]
        return empty_value()

    def evaluate(self, node: Node) -> Value:
        if node.kind == nodes.CONSTANT:
            return node.value
        if node.kind == nodes.REFERENCE:
            return self.single(node.area)
        if node.kind == nodes.BROKEN:
            return error_value("#REF!")
        if node.kind == nodes.NEGATE:
            return apply_negate(self.evaluate(node.args[0]))
        if node.kind == nodes.BINARY:
            left = self.evaluate(node.args[0])
            if left.kind == "error":
                return left
            right = self.evaluate(node.args[1])
            if right.kind == "error":
                return right
            return apply_binary(node.name, left, right)
        return call_function(self, node)

    def single(self, area: Area) -> Value:
        """A reference used where one value is wanted."""
        if area.size() != 1:
            return error_value("#VALUE!")
        return self.cell(area.top * 100 + area.left)
