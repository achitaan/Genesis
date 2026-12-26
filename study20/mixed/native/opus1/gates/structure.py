"""The chosen module as a whole: loops and counts, without unfolding its parts."""
from design import INPUT, OUTPUT, REG, SIGNAL, Module, Op, Signal
from errors import DesignError


def node_name(label: str, name: str) -> str:
    if label == "":
        return name
    return label + "." + name


def named_nodes(expr: list[Op]) -> list[str]:
    return [node_name(op.label, op.name) for op in expr if op.kind == SIGNAL]


def modules_below(top: Module, by_name: dict[str, Module]) -> list[Module]:
    """The chosen module and all modules used in it, each after those that it uses."""
    wanted = {top.name}
    found: list[Module] = []
    for module in reversed(list(by_name.values())):
        if module.name in wanted:
            found.append(module)
            for part in module.parts:
                wanted.add(part.module_name)
    found.reverse()
    return found


def reached_from(start: str, graph: dict[str, list[str]]) -> set[str]:
    seen = {start}
    waiting = [start]
    while len(waiting) > 0:
        node = waiting.pop()
        for other in graph[node]:
            if other not in seen:
                seen.add(other)
                waiting.append(other)
    return seen


def has_loop(graph: dict[str, list[str]]) -> bool:
    """Takes away nodes that nothing left depends on; a loop never becomes free."""
    users: dict[str, int] = {}
    for node in graph:
        users[node] = 0
    for node in graph:
        for other in graph[node]:
            users[other] += 1
    free = [node for node in graph if users[node] == 0]
    removed = 0
    while len(free) > 0:
        node = free.pop()
        removed += 1
        for other in graph[node]:
            users[other] -= 1
            if users[other] == 0:
                free.append(other)
    return removed < len(graph)


def check_loops(top: Module, by_name: dict[str, Module]) -> None:
    # For "MODULE.OUTPUT" the inputs of the module that the output depends on.
    through: dict[str, list[str]] = {}
    for module in modules_below(top, by_name):
        graph: dict[str, list[str]] = {}
        for signal in module.signals:
            if signal.kind == INPUT or signal.kind == REG:
                graph[signal.name] = []
            else:
                graph[signal.name] = named_nodes(signal.expr)
        for part in module.parts:
            for connection in part.connections:
                graph[node_name(part.label, connection.name)] = named_nodes(connection.expr)
            for output in by_name[part.module_name].of_kind(OUTPUT):
                needs = through[node_name(part.module_name, output.name)]
                graph[node_name(part.label, output.name)] = [
                    node_name(part.label, name) for name in needs]
        if has_loop(graph):
            raise DesignError("loop")
        for output in module.of_kind(OUTPUT):
            reached = reached_from(output.name, graph)
            through[node_name(module.name, output.name)] = [
                s.name for s in module.of_kind(INPUT) if s.name in reached]


def bits_of(signals: list[Signal]) -> int:
    total = 0
    for signal in signals:
        total += signal.width
    return total


class Counts:
    """How much there is in a module with all its parts at all levels."""

    def __init__(self) -> None:
        self.registers = 0
        self.register_bits = 0
        self.instances = 0
        self.uses: dict[str, int] = {}


def count_all(top: Module, by_name: dict[str, Module]) -> Counts:
    counts = Counts()
    # How often each module occurs; users always come before the modules they use.
    times: dict[str, int] = {top.name: 1}
    for module in reversed(modules_below(top, by_name)):
        number = times[module.name]
        registers = module.of_kind(REG)
        counts.registers += number * len(registers)
        counts.register_bits += number * bits_of(registers)
        for part in module.parts:
            counts.instances += number
            times[part.module_name] = times.get(part.module_name, 0) + number
    for name in times:
        if name != top.name:
            counts.uses[name] = times[name]
    return counts
