"""Works out parsed formulas from the values of the cells they refer to."""

from fractions import Fraction

from formula.nodes import Call, Chain, Literal, Negation, Node, Reference
from formula.operators import FormulaError, apply_operator, as_number, as_truth, compare
from places import Area, Cell
from values import (
    DIVISION_ERROR,
    EMPTY,
    ERROR,
    GENERAL_DECIMALS,
    NAME_ERROR,
    NOT_FOUND_ERROR,
    NUMBER,
    REF_ERROR,
    VALUE_ERROR,
    Value,
    empty_value,
    number_value,
    round_number,
    truth_value,
)

COLLECTING_FUNCTIONS = ["SUM", "COUNT", "AVG", "MIN", "MAX"]
OPEN_FUNCTIONS = COLLECTING_FUNCTIONS + ["AND", "OR"]  # one or more arguments
ARGUMENT_COUNTS = {"IF": 3, "NOT": 1, "ABS": 1, "ROUND": 2, "LOOKUP": 3}


def _check_call(name: str, count: int) -> None:
    if name in OPEN_FUNCTIONS:
        if count == 0:
            raise FormulaError(VALUE_ERROR)
    elif name not in ARGUMENT_COUNTS:
        raise FormulaError(NAME_ERROR)
    elif ARGUMENT_COUNTS[name] != count:
        raise FormulaError(VALUE_ERROR)


def _collect(name: str, numbers: list[Fraction]) -> Fraction:
    """The result of a collecting function for these numbers."""
    if name == "COUNT":
        return Fraction(len(numbers))
    if not numbers:
        if name == "AVG":
            raise FormulaError(DIVISION_ERROR)
        return Fraction(0)
    if name == "MIN":
        return min(numbers)
    if name == "MAX":
        return max(numbers)
    total = Fraction(0)
    for number in numbers:
        total += number
    if name == "AVG":
        return total / len(numbers)
    return total


class Evaluator:
    """Works out formulas; the values of all cells they use must be known."""

    def __init__(self, values: dict[Cell, Value]) -> None:
        self.values = values

    def evaluate(self, node: Node) -> Value:
        """The value of an expression, never an error: that is raised."""
        if isinstance(node, Literal):
            return node.value
        if isinstance(node, Reference):
            return self._single_cell(node.area)
        if isinstance(node, Negation):
            number = as_number(self.evaluate(node.operand))
            return number_value(-number if node.count % 2 == 1 else number)
        if isinstance(node, Chain):
            return self._chain(node)
        if isinstance(node, Call):
            return self._call(node.name, node.arguments)
        raise FormulaError(REF_ERROR)  # a LostReference

    def _cell(self, cell: Cell) -> Value:
        if cell in self.values:
            return self.values[cell]
        return empty_value()

    def _single_cell(self, area: Area) -> Value:
        if area.size() > 1:
            raise FormulaError(VALUE_ERROR)
        value = self._cell((area.top, area.left))
        if value.kind == ERROR:
            raise FormulaError(value.text)
        return value

    def _chain(self, chain: Chain) -> Value:
        result = self.evaluate(chain.operands[0])
        for index, operator in enumerate(chain.operators):
            right = self.evaluate(chain.operands[index + 1])
            result = apply_operator(result, operator, right)
        return result

    def _call(self, name: str, arguments: list[Node]) -> Value:
        _check_call(name, len(arguments))
        if name in COLLECTING_FUNCTIONS:
            return number_value(_collect(name, self._numbers(arguments)))
        if name == "IF":
            condition = as_truth(self.evaluate(arguments[0]))
            return self.evaluate(arguments[1] if condition else arguments[2])
        if name == "LOOKUP":
            return self._lookup(arguments)
        if name == "ABS":
            return number_value(abs(as_number(self.evaluate(arguments[0]))))
        if name == "ROUND":
            return self._round(arguments)
        truths = [as_truth(self.evaluate(argument)) for argument in arguments]
        if name == "NOT":
            return truth_value(not truths[0])
        if name == "AND":
            return truth_value(all(truths))
        return truth_value(any(truths))

    def _numbers(self, arguments: list[Node]) -> list[Fraction]:
        """The numbers a collecting function takes from its arguments."""
        numbers: list[Fraction] = []
        for argument in arguments:
            if not isinstance(argument, Reference):
                numbers.append(as_number(self.evaluate(argument)))
                continue
            for cell in argument.area.cells():
                value = self._cell(cell)
                if value.kind == ERROR:
                    raise FormulaError(value.text)
                if value.kind == NUMBER:
                    numbers.append(value.number)
        return numbers

    def _round(self, arguments: list[Node]) -> Value:
        number = as_number(self.evaluate(arguments[0]))
        decimals = as_number(self.evaluate(arguments[1]))
        if decimals.denominator != 1 or not 0 <= decimals <= GENERAL_DECIMALS:
            raise FormulaError(VALUE_ERROR)
        return number_value(round_number(number, decimals.numerator))

    def _lookup(self, arguments: list[Node]) -> Value:
        key = self.evaluate(arguments[0])
        searched = arguments[1]
        results = arguments[2]
        if not isinstance(searched, Reference) or not isinstance(results, Reference):
            raise FormulaError(VALUE_ERROR)
        if searched.area.size() != results.area.size():
            raise FormulaError(VALUE_ERROR)
        result_cells = results.area.cells()
        for index, cell in enumerate(searched.area.cells()):
            value = self._cell(cell)
            if value.kind in (EMPTY, ERROR) or not compare(key, "=", value):
                continue
            result = self._cell(result_cells[index])
            if result.kind == ERROR:
                raise FormulaError(result.text)
            return result
        raise FormulaError(NOT_FOUND_ERROR)
