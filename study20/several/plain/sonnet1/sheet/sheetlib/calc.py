"""Working out all cells of a sheet."""
import re
from fractions import Fraction

from .formula.evaluate import Evaluator
from .formula.lexer import WrongFormula
from .formula.parser import parse, references
from .graph import components
from .values import CYCLE, SYNTAX, CellError

_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")


def _constant(content):
    if _NUMBER.fullmatch(content):
        return Fraction(content)
    if content in ("TRUE", "FALSE"):
        return content == "TRUE"
    return content[1:] if content.startswith("'") else content


def calculate(sheet):
    """{cell: value} for every cell of the sheet."""
    values = {}
    trees = {}
    for cell, content in sheet.contents.items():
        if not content.startswith("="):
            values[cell] = _constant(content)
            continue
        try:
            trees[cell] = parse(content[1:])
        except WrongFormula:
            values[cell] = CellError(SYNTAX)

    uses = {}
    for cell, tree in trees.items():
        uses[cell] = set()
        for area in set(references(tree)):
            uses[cell].update(area.occupied(trees))

    evaluator = Evaluator(values)
    # every component comes after those it uses
    for group in components(uses):
        cell = group[0]
        if len(group) > 1 or cell in uses[cell]:
            values.update((c, CellError(CYCLE)) for c in group)
            continue
        try:
            result = evaluator.evaluate(trees[cell])
            values[cell] = Fraction(0) if result is None else result
        except CellError as error:
            values[cell] = error
    return values
