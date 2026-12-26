"""Turns a checked module with all its parts into Python functions that compute it.

Every signal of every part gets a number, its slot in the list of values. Code is generated
only for the signals that a function is asked for and those they depend on.
"""

from analysis import dependency_order
from design import (INPUT, REG, Binary, Choice, Concat, Constant, Invert, Part, Ref, Slice,
                    references)

MAX_NESTING = 20  # deeper expressions are split up, as Python limits brackets in brackets


class Circuit:
    def __init__(self, top):
        self.top = top
        self.slots = {}   # path, a tuple of labels and a name -> slot
        self.widths = []  # by slot
        self.values = {}  # slot -> (path of the instance, expression) if it is computed
        self.regs = []    # triples (slot, path of the instance, Signal)
        self._add_instance((), top, None)
        self.inputs = [self.slots[(signal.name,)] for signal in top.inputs]
        self.outputs = [self.slots[(signal.name,)] for signal in top.outputs]

    def _add_instance(self, path, module, part):
        given = dict(part.inputs) if part else {}
        for signal in module.items:
            if isinstance(signal, Part):
                self._add_instance(path + (signal.label,), signal.module, signal)
                continue
            slot = len(self.widths)
            self.slots[path + (signal.name,)] = slot
            self.widths.append(signal.width)
            if signal.kind == REG:
                self.regs.append((slot, path, signal))
            elif signal.kind != INPUT:
                self.values[slot] = (path, signal.expr)
            elif part:
                self.values[slot] = (path[:-1], given[signal.name])

    def start_values(self):
        values = [0] * len(self.widths)
        for slot, _, signal in self.regs:
            values[slot] = signal.start
        return values

    def _slot(self, path, ref):
        inner = (ref.label,) if ref.label is not None else ()
        return self.slots[path + inner + (ref.name,)]

    def _slots_in(self, path, expr):
        return [self._slot(path, ref) for ref in references(expr)]

    def _needed(self, slots):
        """The computed slots needed for the given ones, each after those it depends on."""
        graph = {}
        pending = list(slots)
        while pending:
            slot = pending.pop()
            if slot not in graph:
                graph[slot] = self._slots_in(*self.values[slot]) if slot in self.values else []
                pending.extend(graph[slot])
        return graph, [slot for slot in dependency_order(graph) if slot in self.values]

    def compile_settle(self, slots):
        """A function f(values) that returns the present values of the slots as a tuple."""
        graph, order = self._needed(slots)
        writer = CodeWriter(self)
        writer.load(slot for slot in graph if slot not in self.values)
        for slot in order:
            writer.assign(slot)
        writer.add("return " + tuple_code(slots))
        return writer.function("settle", "values")

    def compile_clock(self, slots):
        """A function f(values, cycles, record) that runs clock cycles.

        In each one record is called with the tuple of the present values of the slots. The
        registers in values are brought up to date.
        """
        next_slots = [other for _, path, reg in self.regs
                      for other in self._slots_in(path, reg.expr)]
        graph, order = self._needed(slots + next_slots)
        reg_slots = [slot for slot, _, _ in self.regs]
        writer = CodeWriter(self)
        sources = [slot for slot in graph if slot not in self.values]
        writer.load(dict.fromkeys(sources + reg_slots))
        writer.add("for _ in range(cycles):")
        writer.indent = "        "
        for slot in order:
            writer.assign(slot)
        writer.add("record(%s)" % tuple_code(slots))
        for slot, path, reg in self.regs:
            writer.add("n%d = %s" % (slot, writer.code(path, reg.expr)[0]))
        for slot in reg_slots:
            writer.add("v%d = n%d" % (slot, slot))
        writer.indent = "    "
        for slot in reg_slots:
            writer.add("values[%d] = v%d" % (slot, slot))
        return writer.function("clock", "values, cycles, record")


def tuple_code(slots):
    return "(%s)" % "".join("v%d, " % slot for slot in slots)


class CodeWriter:
    """Collects the lines of one generated function, where slot N is the variable vN."""

    def __init__(self, circuit):
        self.circuit = circuit
        self.lines = []
        self.indent = "    "
        self.temporaries = 0

    def add(self, line):
        self.lines.append(self.indent + line)

    def function(self, name, parameters):
        source = "def %s(%s):\n%s\n" % (name, parameters, "\n".join(self.lines))
        namespace = {}
        exec(compile(source, "<circuit>", "exec"), namespace)
        return namespace[name]

    def load(self, slots):
        for slot in slots:
            self.add("v%d = values[%d]" % (slot, slot))

    def assign(self, slot):
        path, expr = self.circuit.values[slot]
        self.add("v%d = %s" % (slot, self.code(path, expr)[0]))

    def code(self, path, expr):
        """Return (code, width, nesting) for an expression; the code is safe as an operand."""
        parts, width = self._parts(path, expr)
        nesting = 1 + max((part[2] for part in parts[1:]), default=-1)
        code = parts[0] % tuple(part[0] for part in parts[1:])
        if nesting > MAX_NESTING:
            name = "t%d" % self.temporaries
            self.temporaries += 1
            self.add("%s = %s" % (name, code))
            return name, width, 0
        return code, width, nesting

    def _parts(self, path, expr):
        """Return ([template, operand...], width), each operand a result of code()."""
        if isinstance(expr, Constant):
            return [str(expr.value)], expr.width
        if isinstance(expr, Ref):
            slot = self.circuit._slot(path, expr)
            return ["v%d" % slot], self.circuit.widths[slot]
        if isinstance(expr, Slice):
            width = expr.high - expr.low + 1
            template = "(%%s >> %d & %d)" % (expr.low, mask(width))
            return [template, self.code(path, expr.ref)], width
        if isinstance(expr, Invert):
            operand = self.code(path, expr.operand)
            return ["(%%s ^ %d)" % mask(operand[1]), operand], operand[1]
        if isinstance(expr, Concat):
            return self._concat([self.code(path, part) for part in expr.parts])
        if isinstance(expr, Choice):
            condition = self.code(path, expr.condition)
            if_true = self.code(path, expr.if_true)
            if_false = self.code(path, expr.if_false)
            return ["(%s if %s else %s)", if_true, condition, if_false], if_true[1]
        assert isinstance(expr, Binary)
        left = self.code(path, expr.left)
        right = self.code(path, expr.right)
        if expr.operator in "+-":
            template = "(%%s %s %%s & %d)" % (expr.operator, mask(left[1]))
            return [template, left, right], left[1]
        if expr.operator in "&^|":
            return ["(%%s %s %%s)" % expr.operator, left, right], left[1]
        return ["(1 if %%s %s %%s else 0)" % expr.operator, left, right], 1

    @staticmethod
    def _concat(operands):
        width = sum(operand[1] for operand in operands)
        templates = []
        below = width
        for operand in operands:
            below -= operand[1]
            templates.append("%%s << %d" % below if below else "%s")
        return ["(%s)" % " | ".join(templates)] + operands, width


def mask(width):
    return (1 << width) - 1
