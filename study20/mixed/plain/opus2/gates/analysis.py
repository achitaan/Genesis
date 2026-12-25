"""Facts about a module with all its parts: loops (stage 3 of the errors) and counts.

Each module is looked at once, however often it is used, so deep designs stay cheap.
"""

from collections import Counter
from dataclasses import dataclass

from design import REG, Part, references
from errors import DesignError


def modules_below(top):
    """The modules used in top at any level and top itself, parts before their users."""
    order = []
    seen = set()

    def visit(module):
        if id(module) in seen:
            return
        seen.add(id(module))
        for part in module.parts:
            visit(part.module)
        order.append(module)

    visit(top)
    return order


# ---- loops ----

def check_loops(top):
    """Raise DesignError if a wire, output or part input depends on itself."""
    through = {}  # id of module -> {output name: names of the inputs it depends on}
    for module in modules_below(top):
        graph = dependencies(module, through)
        reached = reachable_inputs(module, graph)
        through[id(module)] = {signal.name: reached[(None, signal.name)]
                               for signal in module.outputs}


def dependencies(module, through):
    """The graph between the signals of a module and the inputs and outputs of its parts.

    Nodes are pairs (label, name), with label None for the module's own signals.
    """
    graph = {}
    for item in module.items:
        if isinstance(item, Part):
            for name, expr in item.inputs:
                graph[(item.label, name)] = nodes_in(expr)
            for output, inputs in through[id(item.module)].items():
                graph[(item.label, output)] = [(item.label, name) for name in inputs]
        elif item.expr is None or item.kind == REG:
            graph[(None, item.name)] = []
        else:
            graph[(None, item.name)] = nodes_in(item.expr)
    return graph


def nodes_in(expr):
    return list(dict.fromkeys((ref.label, ref.name) for ref in references(expr)))


def reachable_inputs(module, graph):
    """For every node the names of the module's inputs that it depends on."""
    inputs = {(None, signal.name): {signal.name} for signal in module.inputs}
    reached = {}
    for node in dependency_order(graph):
        found = set(inputs.get(node, ()))
        for other in graph[node]:
            found |= reached[other]
        reached[node] = found
    return reached


def dependency_order(graph):
    """The nodes of a graph, each after those it depends on; DesignError if there is a loop."""
    order = []
    open_nodes = set()
    done = set()
    for root in graph:
        if root in done:
            continue
        open_nodes.add(root)
        stack = [(root, iter(graph[root]))]
        while stack:
            node, others = stack[-1]
            for other in others:
                if other in open_nodes:
                    raise DesignError
                if other not in done:
                    open_nodes.add(other)
                    stack.append((other, iter(graph[other])))
                    break
            else:
                stack.pop()
                open_nodes.remove(node)
                done.add(node)
                order.append(node)
    return order


# ---- counts ----

@dataclass
class Counts:
    registers: int
    register_bits: int
    uses: Counter  # module name -> number of parts at all levels


def count(top):
    counts = {}
    for module in modules_below(top):
        regs = module.regs
        total = Counts(len(regs), sum(reg.width for reg in regs), Counter())
        for part in module.parts:
            inner = counts[id(part.module)]
            total.registers += inner.registers
            total.register_bits += inner.register_bits
            total.uses[part.module_name] += 1
            total.uses.update(inner.uses)
        counts[id(module)] = total
    return counts[id(top)]
