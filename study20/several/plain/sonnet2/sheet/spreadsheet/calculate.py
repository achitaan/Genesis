"""Works out the values of all cells of a sheet.

Cells are grouped into strongly connected components of the reference graph
(Tarjan, without recursion so that long chains of cells are no problem). The
components come out with everything they refer to first, so each formula can
be worked out from already known values.
"""
from fractions import Fraction

from .content import constant_value, formula_source
from .formula.evaluator import Evaluator
from .formula.parser import parse
from .values import CYCLE, SYNTAX, VALUE, FormulaError


def calculate(contents):
    """Map each Cell of contents (Cell -> content) to its value."""
    values = {}
    formulas = {}
    for cell, content in contents.items():
        source = formula_source(content)
        if source is None:
            values[cell] = constant_value(content)
            continue
        formula = parse(source)
        if formula is None:
            values[cell] = SYNTAX
        else:
            formulas[cell] = formula

    edges = _reference_graph(contents, formulas)
    # Placeholders let area lookups know which cells are not empty.
    for cell in formulas:
        values[cell] = None
    evaluator = Evaluator(values)
    for component in _components(edges):
        first = component[0]
        if len(component) > 1 or first in edges[first]:
            for cell in component:
                values[cell] = CYCLE
        elif first in formulas:
            values[first] = _result(evaluator, formulas[first].tree)
    return values


def _result(evaluator, tree):
    try:
        value = evaluator.evaluate(tree)
    except FormulaError as failure:
        return failure.error
    except RecursionError:
        return VALUE
    return Fraction(0) if value is None else value


def _reference_graph(contents, formulas):
    """Cell -> the non-empty cells its formula refers to."""
    present = Evaluator(contents)
    edges = {}
    for cell in formulas:
        targets = set()
        for area in set(formulas[cell].areas):
            targets.update(present.cells_in(area))
        edges[cell] = targets
    for cell in contents:
        edges.setdefault(cell, set())
    return edges


def _components(edges):
    index = {}
    low = {}
    stack = []
    on_stack = set()
    for root in edges:
        if root in index:
            continue
        work = [(root, iter(edges[root]))]
        index[root] = low[root] = len(index)
        stack.append(root)
        on_stack.add(root)
        while work:
            node, targets = work[-1]
            for target in targets:
                if target not in index:
                    index[target] = low[target] = len(index)
                    stack.append(target)
                    on_stack.add(target)
                    work.append((target, iter(edges[target])))
                    break
                if target in on_stack:
                    low[node] = min(low[node], index[target])
            else:
                work.pop()
                if work:
                    parent = work[-1][0]
                    low[parent] = min(low[parent], low[node])
                if low[node] == index[node]:
                    component = []
                    while not component or component[-1] != node:
                        member = stack.pop()
                        on_stack.discard(member)
                        component.append(member)
                    yield component
