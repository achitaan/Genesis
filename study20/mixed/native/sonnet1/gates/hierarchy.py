"""Facts about a module together with all its parts.

Modules only use earlier modules, so one pass in file order is enough and
no part has to be visited more than once.
"""

from model import Module, Op


class Summary:
    def __init__(self):
        self.has_loop = False
        # For each output: the inputs of the module that it depends on.
        self.depends: dict[str, set[str]] = {}
        self.registers = 0
        self.register_bits = 0
        self.instances = 0
        self.uses: dict[str, int] = {}


def references(code: list[Op]) -> list[str]:
    found: list[str] = []
    for op in code:
        if op.kind == "signal":
            if op.label == "":
                found.append(op.name)
            else:
                found.append(op.label + "." + op.name)
    return found


def dependency_graph(module: Module, done: dict[str, Summary]) -> dict[str, list[str]]:
    """Nodes are signals of the module and the ports of its parts."""
    graph: dict[str, list[str]] = {}
    for signal in module.signals:
        if signal.kind == "input" or signal.kind == "reg":
            graph[signal.name] = []
        else:
            graph[signal.name] = references(signal.code)
    for part in module.parts:
        for argument in part.arguments:
            graph[part.label + "." + argument.name] = references(argument.code)
        depends = done[part.module_name].depends
        for output in depends:
            graph[part.label + "." + output] = [part.label + "." + i for i in depends[output]]
    return graph


def sort_graph(graph: dict[str, list[str]]) -> list[str]:
    """The nodes, each after those it depends on; short if there is a loop."""
    waiting: dict[str, int] = {}
    users: dict[str, list[str]] = {}
    for node in graph:
        users[node] = []
    for node in graph:
        waiting[node] = len(graph[node])
        for other in graph[node]:
            users[other].append(node)
    order = [node for node in graph if waiting[node] == 0]
    position = 0
    while position < len(order):
        for user in users[order[position]]:
            waiting[user] -= 1
            if waiting[user] == 0:
                order.append(user)
        position += 1
    return order


def find_dependencies(module: Module, graph: dict[str, list[str]],
                      order: list[str]) -> dict[str, set[str]]:
    inputs = set([s.name for s in module.of_kind("input")])
    reached: dict[str, set[str]] = {}
    for node in order:
        found: set[str] = set()
        if node in inputs:
            found.add(node)
        for other in graph[node]:
            found.update(reached[other])
        reached[node] = found
    result: dict[str, set[str]] = {}
    for signal in module.of_kind("output"):
        result[signal.name] = reached[signal.name]
    return result


def summarize_module(module: Module, done: dict[str, Summary]) -> Summary:
    summary = Summary()
    for signal in module.of_kind("reg"):
        summary.registers += 1
        summary.register_bits += signal.width
    for part in module.parts:
        child = done[part.module_name]
        summary.has_loop = summary.has_loop or child.has_loop
        summary.registers += child.registers
        summary.register_bits += child.register_bits
        summary.instances += 1 + child.instances
        summary.uses[part.module_name] = summary.uses.get(part.module_name, 0) + 1
        for name in child.uses:
            summary.uses[name] = summary.uses.get(name, 0) + child.uses[name]
    graph = dependency_graph(module, done)
    order = sort_graph(graph)
    if len(order) < len(graph):
        summary.has_loop = True
    if summary.has_loop:
        # Nothing will be computed from this module; leave no dependencies.
        for signal in module.of_kind("output"):
            summary.depends[signal.name] = set()
    else:
        summary.depends = find_dependencies(module, graph, order)
    return summary


def summarize(modules: list[Module]) -> dict[str, Summary]:
    done: dict[str, Summary] = {}
    for module in modules:
        done[module.name] = summarize_module(module, done)
    return done
