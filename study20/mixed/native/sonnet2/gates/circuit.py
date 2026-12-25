"""The chosen module with all its parts as one flat list of signals."""
from errors import loop_error
from nodes import Binary, Choose, Constant, Invert, Join, Read


class Scope:
    """One instance of a module: where each of its signals is."""

    def __init__(self, module):
        self.module = module
        self.index_of = {}
        self.parts = {}


class Circuit:
    def __init__(self, module):
        self.widths = []
        self.drivers = []      # for wires, outputs and part inputs
        self.registers = []    # signal numbers
        self.next_values = []  # one expression for each register
        self.starts = []
        self.instances = 0
        self.register_bits = 0
        self.uses = {}
        self.order = []        # driven signals, each after what it needs
        self.top = self.add_scope(module)
        self.connect(self.top)
        self.sort()

    def add_scope(self, module):
        """Numbers the signals of an instance and of all its parts."""
        scope = Scope(module)
        for signal in module.signals:
            scope.index_of[signal.name] = len(self.widths)
            self.widths.append(signal.width)
            self.drivers.append(None)
        for part in module.parts:
            self.instances += 1
            name = part.module.name
            self.uses[name] = self.uses.get(name, 0) + 1
            scope.parts[part.label] = self.add_scope(part.module)
        return scope

    def connect(self, scope):
        for signal in scope.module.signals:
            index = scope.index_of[signal.name]
            if signal.kind == "reg":
                self.registers.append(index)
                self.starts.append(signal.start)
                self.next_values.append(self.build(scope, signal.expr))
                self.register_bits += signal.width
            elif signal.kind != "input":
                self.drivers[index] = self.build(scope, signal.expr)
        for part in scope.module.parts:
            inner = scope.parts[part.label]
            for i in range(len(part.arg_names)):
                index = inner.index_of[part.arg_names[i]]
                self.drivers[index] = self.build(scope, part.arg_exprs[i])
            self.connect(inner)

    def build(self, scope, expr):
        kind = expr.kind
        if kind == "const":
            return Constant(expr.value)
        if kind == "signal":
            owner = scope
            if expr.label != "":
                owner = scope.parts[expr.label]
            index = owner.index_of[expr.name]
            low = 0
            if expr.sliced:
                low = expr.low
            return Read(index, low, (1 << expr.width) - 1)
        items = [self.build(scope, arg) for arg in expr.args]
        mask = (1 << expr.width) - 1
        if kind == "~":
            return Invert(items[0], mask)
        if kind == "?":
            return Choose(items[0], items[1], items[2])
        if kind == "{}":
            return Join(items, [arg.width for arg in expr.args])
        return Binary(kind, items[0], items[1], mask)

    def needs(self, index):
        found = []
        driver = self.drivers[index]
        if driver is not None:
            driver.sources(found)
        return found

    def sort(self):
        """Orders the driven signals; ends with an error if there is a loop."""
        state = [0] * len(self.widths)  # 0 new, 1 on the path, 2 done
        for first in range(len(self.widths)):
            if state[first] != 0:
                continue
            state[first] = 1
            path = [first]
            waiting = [self.needs(first)]
            while len(path) > 0:
                if len(waiting[-1]) == 0:
                    index = path.pop()
                    waiting.pop()
                    state[index] = 2
                    if self.drivers[index] is not None:
                        self.order.append(index)
                    continue
                index = waiting[-1].pop()
                if state[index] == 1:
                    loop_error()
                if state[index] == 0:
                    state[index] = 1
                    path.append(index)
                    waiting.append(self.needs(index))

    def find(self, path):
        """The number of the signal named by labels and a name, or -1."""
        scope = self.top
        for label in path[:-1]:
            if label not in scope.parts:
                return -1
            scope = scope.parts[label]
        return scope.index_of.get(path[-1], -1)

    def reset(self):
        values = [0] * len(self.widths)
        for i in range(len(self.registers)):
            values[self.registers[i]] = self.starts[i]
        return values

    def settle(self, values):
        drivers = self.drivers
        for index in self.order:
            values[index] = drivers[index].evaluate(values)

    def clock(self, values):
        """Gives all registers their new values at the same moment."""
        new_values = [expr.evaluate(values) for expr in self.next_values]
        for i in range(len(new_values)):
            values[self.registers[i]] = new_values[i]
