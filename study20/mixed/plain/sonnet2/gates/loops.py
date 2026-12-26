"""Stage 3 of the design errors: combinational loops.

Each module is examined once. Its parts are represented by which of their
inputs each of their outputs depends on.
"""
from errors import DesignError
from graph import Cycle, topological_order
from hierarchy import modules_below
from model import references


def _examine(module, summaries):
    """Return {output: set of inputs it depends on}; raise Cycle on a loop."""
    edges = {}
    for signal in module.signals():
        # A register depends on nothing; inputs have no expression.
        if signal.kind in ("wire", "output"):
            edges[(None, signal.name)] = references(signal.expr)
        else:
            edges[(None, signal.name)] = []
    for part in module.parts():
        for name, expr in part.arguments:
            edges[(part.label, name)] = references(expr)
        for output, inputs in summaries[part.module_name].items():
            edges[(part.label, output)] = [(part.label, i) for i in inputs]
    depends = {}
    for node in topological_order(edges):
        label, name = node
        if label is None and module.names[name].kind == "input":
            depends[node] = frozenset([name])
        else:
            depends[node] = frozenset().union(
                *[depends[other] for other in edges[node]])
    return {s.name: depends[(None, s.name)] for s in module.signals("output")}


def verify(top, by_name):
    summaries = {}
    try:
        for module in modules_below(top, by_name):
            summaries[module.name] = _examine(module, summaries)
    except Cycle:
        raise DesignError()
