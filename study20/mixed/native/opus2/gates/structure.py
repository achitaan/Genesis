"""Facts about a module with all its parts: loops (stage 3) and counts."""
from errors import DesignError
from model import INPUT, OUTPUT, REG, Design, Module, signals_in


def modules_below(design: Design, top: Module) -> list[Module]:
    """The top module and all that it uses, directly or not, in the order of the file."""
    needed = {top.name}
    found: list[Module] = []
    for module in reversed(design.modules):  # a module uses only earlier ones
        if module.name in needed:
            found.append(module)
            for part in module.parts:
                needed.add(part.module)
    found.reverse()
    return found


def dependency_order(needs: list[list[int]]) -> list[int]:
    """All nodes, each one after those it needs. A loop is a DesignError."""
    order: list[int] = []
    state = [0] * len(needs)  # 0 new, 1 begun, 2 done
    for first in range(len(needs)):
        if state[first] != 0:
            continue
        state[first] = 1
        path = [first]
        following = [0]  # for each node of the path, which need comes next
        while len(path) > 0:
            node = path[-1]
            if following[-1] == len(needs[node]):
                state[node] = 2
                order.append(node)
                path.pop()
                following.pop()
                continue
            need = needs[node][following[-1]]
            following[-1] += 1
            if state[need] == 1:
                raise DesignError(0)
            if state[need] == 0:
                state[need] = 1
                path.append(need)
                following.append(0)
    return order


class NeedsGraph:
    """What the signals of one module, and the inputs and outputs of its parts, depend on."""

    def __init__(self) -> None:
        self.names: list[str] = []
        self.numbers: dict[str, int] = {}
        self.needs: list[list[int]] = []

    def number(self, name: str) -> int:
        if name not in self.numbers:
            self.numbers[name] = len(self.names)
            self.names.append(name)
            self.needs.append([])
        return self.numbers[name]

    def add(self, name: str, needed: list[str]) -> None:
        node = self.number(name)
        for other in needed:
            other_node = self.number(other)
            self.needs[node].append(other_node)


def inputs_behind_outputs(module: Module, known: dict[str, dict[str, list[str]]]
                          ) -> dict[str, list[str]]:
    """For each output, the inputs it depends on; `known` has the same for the used modules."""
    graph = NeedsGraph()
    for signal in module.signals:
        if signal.kind == INPUT or signal.kind == REG:
            graph.add(signal.name, [])
        else:
            graph.add(signal.name, signals_in(signal.expr))
    for part in module.parts:
        for connection in part.connections:
            graph.add(part.label + "." + connection.name, signals_in(connection.expr))
        behind_part = known[part.module]
        for output in behind_part:
            graph.add(part.label + "." + output,
                      [part.label + "." + name for name in behind_part[output]])
    behind: list[set[str]] = [set() for _ in graph.names]
    for signal in module.of_kind(INPUT):
        behind[graph.number(signal.name)].add(signal.name)
    for node in dependency_order(graph.needs):
        for need in graph.needs[node]:
            behind[node].update(behind[need])
    result: dict[str, list[str]] = {}
    for signal in module.of_kind(OUTPUT):
        result[signal.name] = sorted(behind[graph.number(signal.name)])
    return result


def check_loops(design: Design, top: Module) -> None:
    known: dict[str, dict[str, list[str]]] = {}
    for module in modules_below(design, top):
        known[module.name] = inputs_behind_outputs(module, known)


class Counts:
    """How much there is in a module with all its parts."""

    def __init__(self) -> None:
        self.registers = 0
        self.register_bits = 0
        self.uses: dict[str, int] = {}


def count_all(design: Design, top: Module) -> Counts:
    known: dict[str, Counts] = {}
    for module in modules_below(design, top):
        counts = Counts()
        for signal in module.of_kind(REG):
            counts.registers += 1
            counts.register_bits += signal.width
        for part in module.parts:
            inner = known[part.module]
            counts.registers += inner.registers
            counts.register_bits += inner.register_bits
            counts.uses[part.module] = counts.uses.get(part.module, 0) + 1
            for name in inner.uses:
                counts.uses[name] = counts.uses.get(name, 0) + inner.uses[name]
        known[module.name] = counts
    return known[top.name]
