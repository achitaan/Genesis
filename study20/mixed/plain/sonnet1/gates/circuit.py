"""A chosen module with all its parts, flattened and compiled to Python.

Every signal of every instance is a slot in a list of values.
"""

from analysis import order_graph


class Circuit:
    def __init__(self, module):
        self.module = module
        self.start = []       # first value of each slot
        self.drivers = {}     # slot -> (code, scope) for combinational slots
        self.registers = []   # (slot, code, scope)
        self.scopes = {}      # tuple of labels -> {signal name: (slot, width)}
        self.inputs = [(s.name, self.slot(), s.width)
                       for s in module.signals("input")]
        given = {name: slot for name, slot, _ in self.inputs}
        self.build(module, (), given)
        self.compile()

    def slot(self, value=0):
        self.start.append(value)
        return len(self.start) - 1

    def build(self, module, path, input_slots):
        signals = self.scopes[path] = {}
        parts = {}
        scope = (signals, parts)
        for item in module.items:
            if item.kind == "input":
                signals[item.name] = (input_slots[item.name], item.width)
            elif item.kind != "part":
                signals[item.name] = (self.slot(item.start), item.width)
        for part in module.parts():
            slots = {s.name: self.slot() for s in part.module.signals("input")}
            self.build(part.module, path + (part.name,), slots)
            parts[part.name] = self.scopes[path + (part.name,)]
            for name, code in part.arguments:
                self.drivers[slots[name]] = (code, scope)
        for item in module.items:
            if item.kind in ("wire", "output"):
                self.drivers[signals[item.name][0]] = (item.expr, scope)
            elif item.kind == "reg":
                self.registers.append((signals[item.name][0], item.expr, scope))

    def lookup(self, labels, name):
        return self.scopes[tuple(labels)][name]

    def dependencies(self, code, scope):
        signals, parts = scope
        for operation in code:
            if operation[0] == "ref":
                yield signals[operation[1]][0]
            elif operation[0] == "part":
                yield parts[operation[1]][operation[2]][0]

    def translate(self, code, scope, target, lines):
        """Append statements that put the value of code into target."""
        signals, parts = scope
        stack = []  # (text, width); text is a name or a number
        count = 0

        def push(text, width):
            nonlocal count
            name = "t%d" % count
            count += 1
            lines.append("%s = %s" % (name, text))
            stack.append((name, width))

        for operation in code:
            kind = operation[0]
            if kind == "ref":
                slot, width = signals[operation[1]]
                stack.append(("v%d" % slot, width))
            elif kind == "part":
                slot, width = parts[operation[1]][operation[2]]
                stack.append(("v%d" % slot, width))
            elif kind == "const":
                stack.append((str(operation[1]), operation[2]))
            elif kind == "slice":
                _, high, low = operation
                text, _ = stack.pop()
                width = high - low + 1
                push("(%s >> %d) & %d" % (text, low, (1 << width) - 1), width)
            elif kind == "not":
                text, width = stack.pop()
                push("%s ^ %d" % (text, (1 << width) - 1), width)
            elif kind == "cat":
                values = stack[-operation[1]:]
                del stack[-operation[1]:]
                push(*values[0])
                for text, width in values[1:]:
                    high, high_width = stack.pop()
                    push("(%s << %d) | %s" % (high, width, text),
                         high_width + width)
            elif kind == "bin":
                right, _ = stack.pop()
                left, width = stack.pop()
                symbol = operation[1]
                if symbol in ("+", "-"):
                    push("(%s %s %s) & %d"
                         % (left, symbol, right, (1 << width) - 1), width)
                elif symbol in ("&", "|", "^"):
                    push("%s %s %s" % (left, symbol, right), width)
                else:
                    push("1 if %s %s %s else 0" % (left, symbol, right), 1)
            elif kind == "cond":
                no, _ = stack.pop()
                yes, width = stack.pop()
                condition, _ = stack.pop()
                push("%s if %s else %s" % (yes, condition, no), width)
        lines.append("%s = %s" % (target, stack[0][0]))

    def compile(self):
        graph = {slot: list(self.dependencies(code, scope))
                 for slot, (code, scope) in self.drivers.items()}
        self.order = order_graph(graph)
        self.combinational = []
        for slot in self.order:
            code, scope = self.drivers[slot]
            self.translate(code, scope, "v%d" % slot, self.combinational)
        self.next_values = []
        for slot, code, scope in self.registers:
            self.translate(code, scope, "n%d" % slot, self.next_values)
        self.held = [slot for _, slot, _ in self.inputs]
        self.held += [slot for slot, _, _ in self.registers]
        self.settle = self.make_settle()

    def load(self):
        return ["v%d = s[%d]" % (slot, slot) for slot in self.held]

    def make(self, header, body):
        source = header + "\n" + "".join("    %s\n" % line for line in body)
        namespace = {}
        exec(compile(source, "<circuit>", "exec"), namespace)
        return namespace["f"]

    def make_settle(self):
        body = self.load() + self.combinational
        body += ["s[%d] = v%d" % (slot, slot) for slot in self.order]
        return self.make("def f(s):", body or ["pass"])

    def make_stepper(self, watched):
        """f(s, cycles, record): run cycles, recording the watched slots."""
        row = "record((%s))" % "".join("v%d, " % slot for slot in watched)
        loop = self.combinational + [row] + self.next_values
        loop += ["v%d = n%d" % (slot, slot) for slot, _, _ in self.registers]
        body = self.load() + ["for _ in range(cycles):"]
        body += ["    " + line for line in loop]
        body += ["s[%d] = v%d" % (slot, slot) for slot, _, _ in self.registers]
        return self.make("def f(s, cycles, record):", body)
