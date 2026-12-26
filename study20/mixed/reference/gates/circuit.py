"""A module with everything below it, flattened to numbered signals."""
from collections import Counter


class LoopError(Exception):
    """A value depends on itself without a register in between."""


class Scope:
    """One instance: where its names live in the flat circuit."""

    def __init__(self, circuit, module, prefix):
        self.slots = {}
        self.children = {}
        for item in module.declarations:
            slot = circuit.add_signal(prefix + item.name, item)
            self.slots[item.name] = slot
        for use in module.uses:
            circuit.used[use.module_name] += 1
            self.children[use.label] = Scope(circuit, use.module, prefix + use.label + ".")
        for item in module.declarations:
            if item.expression is not None:
                target = circuit.nexts if item.kind == "reg" else circuit.feeds
                target[self.slots[item.name]] = (item.expression, self)
        for use in module.uses:
            child = self.children[use.label]
            for port, expression in use.connections:
                circuit.feeds[child.slots[port]] = (expression, self)

    def slot_of(self, key):
        if isinstance(key, tuple):
            label, port = key
            return self.children[label].slots[port]
        return self.slots[key]


class Circuit:
    def __init__(self, module):
        self.module = module
        self.widths = []
        self.starts = []
        self.registers = []
        self.slots = {}
        self.feeds = {}
        self.nexts = {}
        self.used = Counter()
        Scope(self, module, "")
        self.inputs = [self.slots[d.name] for d in module.ports("input")]
        self.outputs = [self.slots[d.name] for d in module.ports("output")]
        self.order = []
        self.sort_feeds()

    def port_names(self):
        return [d.name for kind in ("input", "output") for d in self.module.ports(kind)]

    def add_signal(self, path, declaration):
        slot = len(self.widths)
        self.slots[path] = slot
        self.widths.append(declaration.width)
        self.starts.append(declaration.start)
        if declaration.kind == "reg":
            self.registers.append(slot)
        return slot

    def sort_feeds(self):
        """Order the fed signals so that each follows what it depends on."""
        sources = {}
        for slot, (expression, scope) in self.feeds.items():
            found = {scope.slot_of(key) for key in expression.keys()}
            sources[slot] = [source for source in found if source in self.feeds]
        waiting = {slot: len(found) for slot, found in sources.items()}
        readers = {slot: [] for slot in self.feeds}
        for slot, found in sources.items():
            for source in found:
                readers[source].append(slot)
        ready = [slot for slot, count in waiting.items() if not count]
        while ready:
            slot = ready.pop()
            self.order.append(slot)
            for reader in readers[slot]:
                waiting[reader] -= 1
                if not waiting[reader]:
                    ready.append(reader)
        if len(self.order) < len(self.feeds):
            raise LoopError

    def compiled(self, feeds, slots):
        """Pairs of a slot and a function that computes its value from all values."""
        codes = [(slot, feeds[slot][0].code(feeds[slot][1].slot_of)) for slot in slots]
        return [(slot, eval(f"lambda v: {code}")) for slot, code in codes]


class Simulation:
    """The present values of all signals of a circuit."""

    def __init__(self, circuit):
        self.values = list(circuit.starts)
        self.logic = circuit.compiled(circuit.feeds, circuit.order)
        self.memory = circuit.compiled(circuit.nexts, circuit.nexts)

    def settle(self):
        values = self.values
        for slot, compute in self.logic:
            values[slot] = compute(values)

    def clock(self):
        """All registers take their next value at once."""
        values = self.values
        for slot, value in [(slot, compute(values)) for slot, compute in self.memory]:
            values[slot] = value
