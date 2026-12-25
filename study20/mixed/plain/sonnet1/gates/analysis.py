"""Stage 3 (loops) and the counts of a module with all its parts.

Every module is looked at once, however often it is used.
"""

from collections import Counter

from errors import DesignError


class Summary:
    def __init__(self):
        self.output_inputs = {}  # output name -> names of inputs it depends on
        self.registers = 0
        self.register_bits = 0
        self.instances = 0
        self.uses = Counter()


def references(code):
    for operation in code:
        if operation[0] == "ref":
            yield operation[1]
        elif operation[0] == "part":
            yield (operation[1], operation[2])


def order_graph(graph):
    """Nodes with all they depend on before them; raises on a loop."""
    order = []
    state = {}  # 1 while being visited, 2 when done
    for root in graph:
        if root in state:
            continue
        state[root] = 1
        stack = [(root, iter(graph[root]))]
        while stack:
            node, rest = stack[-1]
            for other in rest:
                if other not in graph:
                    continue
                if state.get(other) == 1:
                    raise DesignError("loop")
                if other not in state:
                    state[other] = 1
                    stack.append((other, iter(graph[other])))
                    break
            else:
                stack.pop()
                state[node] = 2
                order.append(node)
    return order


def summarize(module, done):
    """Return the Summary of module; done maps modules already looked at."""
    if module in done:
        return done[module]
    summary = Summary()
    graph = {}
    for item in module.items:
        if item.kind in ("wire", "output"):
            graph[item.name] = list(references(item.expr))
        elif item.kind == "reg":
            summary.registers += 1
            summary.register_bits += item.width
        elif item.kind == "part":
            child = summarize(item.module, done)
            summary.registers += child.registers
            summary.register_bits += child.register_bits
            summary.instances += 1 + child.instances
            summary.uses[item.module.name] += 1
            summary.uses.update(child.uses)
            for name, code in item.arguments:
                graph[(item.name, "<", name)] = list(references(code))
            for name, inputs in child.output_inputs.items():
                graph[(item.name, name)] = [(item.name, "<", i) for i in inputs]

    inputs = [s.name for s in module.signals("input")]
    bit = {name: 1 << i for i, name in enumerate(inputs)}
    masks = {}
    for node in order_graph(graph):
        mask = 0
        for other in graph[node]:
            mask |= bit.get(other, 0) if other not in graph else masks[other]
        masks[node] = mask
    for output in module.signals("output"):
        mask = masks[output.name]
        summary.output_inputs[output.name] = [n for n in inputs if mask & bit[n]]
    done[module] = summary
    return summary
