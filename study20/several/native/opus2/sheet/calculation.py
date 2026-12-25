"""Finds the values of all cells of a document."""

from fractions import Fraction

from document import Document
from formula.evaluator import Evaluator
from formula.lexer import FormulaSyntaxError
from formula.nodes import Formula
from formula.operators import FormulaError
from formula.parser import parse_formula
from places import DIGITS, Cell
from values import (
    CYCLE_ERROR,
    EMPTY,
    NUMBER,
    SYNTAX_ERROR,
    Value,
    empty_value,
    error_value,
    number_value,
    show_fixed,
    show_value,
    text_value,
    truth_value,
)


def _is_digits(text: str) -> bool:
    return text != "" and all(char in DIGITS for char in text)


def _is_number(content: str) -> bool:
    size = content[1:] if content.startswith("-") else content
    whole, point, decimals = size.partition(".")
    return _is_digits(whole) and (point == "" or _is_digits(decimals))


def _constant(content: str) -> Value:
    """The value of a content that is not a formula."""
    if _is_number(content):
        return number_value(Fraction(content))
    if content == "TRUE":
        return truth_value(True)
    if content == "FALSE":
        return truth_value(False)
    if content.startswith("'"):
        return text_value(content[1:])
    return text_value(content)


class _Ordering:
    """Orders formula cells so that each comes after those it refers to.

    This is Tarjan's search for strongly connected components, without
    recursion because chains of references can be long. The cells of a
    component with more than one cell, or that refer to themselves, are those
    on a circle.
    """

    def __init__(self, references: dict[Cell, list[Cell]]) -> None:
        self.references = references
        self.order: list[Cell] = []
        self.circular: set[Cell] = set()
        self._numbers: dict[Cell, int] = {}
        self._lowest: dict[Cell, int] = {}
        self._open: list[Cell] = []
        self._is_open: set[Cell] = set()

    def run(self) -> None:
        for cell in self.references:
            if cell not in self._numbers:
                self._visit(cell)

    def _enter(self, cell: Cell) -> None:
        self._numbers[cell] = len(self._numbers)
        self._lowest[cell] = self._numbers[cell]
        self._open.append(cell)
        self._is_open.add(cell)

    def _visit(self, start: Cell) -> None:
        self._enter(start)
        path = [start]
        next_index = [0]  # for each cell of the path, the next reference
        while path:
            cell = path[-1]
            targets = self.references[cell]
            index = next_index[-1]
            if index < len(targets):
                next_index[-1] = index + 1
                target = targets[index]
                if target not in self._numbers:
                    self._enter(target)
                    path.append(target)
                    next_index.append(0)
                elif target in self._is_open:
                    self._lowest[cell] = min(self._lowest[cell], self._numbers[target])
                continue
            path.pop()
            next_index.pop()
            if path:
                parent = path[-1]
                self._lowest[parent] = min(self._lowest[parent], self._lowest[cell])
            if self._lowest[cell] == self._numbers[cell]:
                self._close(cell)

    def _close(self, first: Cell) -> None:
        """Takes the finished component that was entered with this cell."""
        component: list[Cell] = []
        while not component or component[-1] != first:
            cell = self._open.pop()
            self._is_open.remove(cell)
            component.append(cell)
        self.order.extend(component)
        if len(component) > 1 or first in self.references[first]:
            self.circular.update(component)


def _formula_references(formulas: dict[Cell, Formula]) -> dict[Cell, list[Cell]]:
    """For each formula cell the formula cells it refers to."""
    result: dict[Cell, list[Cell]] = {}
    for cell, formula in formulas.items():
        targets: list[Cell] = []
        for area in formula.areas:
            for target in area.cells():
                if target in formulas:
                    targets.append(target)
        result[cell] = targets
    return result


def _formula_value(formula: Formula, evaluator: Evaluator) -> Value:
    try:
        value = evaluator.evaluate(formula.root)
    except FormulaError as error:
        return error_value(error.code)
    if value.kind == EMPTY:
        return number_value(Fraction(0))
    return value


def calculate(document: Document) -> dict[Cell, Value]:
    """The values of all cells that have a content."""
    values: dict[Cell, Value] = {}
    formulas: dict[Cell, Formula] = {}
    for cell, content in document.contents.items():
        if not content.startswith("="):
            values[cell] = _constant(content)
            continue
        try:
            formulas[cell] = parse_formula(content[1:])
        except FormulaSyntaxError:
            values[cell] = error_value(SYNTAX_ERROR)
    ordering = _Ordering(_formula_references(formulas))
    ordering.run()
    evaluator = Evaluator(values)
    for cell in ordering.order:
        if cell in ordering.circular:
            values[cell] = error_value(CYCLE_ERROR)
        else:
            values[cell] = _formula_value(formulas[cell], evaluator)
    return values


class Results:
    """The values of a document and their looks in its columns."""

    def __init__(self, document: Document) -> None:
        self.document = document
        self.values = calculate(document)

    def value(self, cell: Cell) -> Value:
        if cell in self.values:
            return self.values[cell]
        return empty_value()

    def shown(self, cell: Cell) -> str:
        value = self.value(cell)
        column = cell[1]
        if value.kind == NUMBER and column in self.document.decimals:
            return show_fixed(value.number, self.document.decimals[column])
        return show_value(value)
