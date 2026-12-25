"""Flattens a chosen module with its parts and compiles it to Python.

Every signal of every instance gets a number. `v<number>` is the name of
its value in the generated code.
"""
from graph import topological_order
from model import references


class Circuit:
    def __init__(self):
        self.widths = []
        self.paths = {}       # "u1.u2.t" -> number
        self.inputs = []      # [(name, number)] of the chosen module
        self.outputs = []     # likewise
        self.registers = []   # [(number, start, expr, scope)]
        self.wiring = {}      # number -> (expr, scope) for computed signals

    def compile(self):
        """Prepare the functions `values` and `clock`."""
        edges = {
            number: [scope[ref] for ref in references(expr)]
            for number, (expr, scope) in self.wiring.items()}
        order = [n for n in topological_order(edges) if n in self.wiring]
        self._logic = _Writer(self.widths)
        for number in order:
            self._logic.assign("v%d" % number, *self.wiring[number])
        self.values = self._function(
            "values(IN, REG)",
            self._load() + self._logic.lines
            + ["return (%s)" % "".join("v%d, " % i
                                       for i in range(len(self.widths)))])

    def _load(self):
        lines = ["v%d = IN[%d]" % (number, i)
                 for i, (_, number) in enumerate(self.inputs)]
        lines += ["v%d = REG[%d]" % (register[0], i)
                  for i, register in enumerate(self.registers)]
        return lines

    def clock(self, watched):
        """A function running `cycles` cycles, recording the watched values.

        It appends one tuple per cycle to `rows` and updates REG.
        """
        body = list(self._logic.lines)
        body.append("append((%s))" % "".join("v%d, " % n for n in watched))
        following = _Writer(self.widths)
        for i, (_, _, expr, scope) in enumerate(self.registers):
            following.assign("n%d" % i, expr, scope)
        body += following.lines
        body += ["v%d = n%d" % (register[0], i)
                 for i, register in enumerate(self.registers)]
        lines = self._load() + ["append = rows.append",
                                "for _ in range(cycles):"]
        lines += ["    " + line for line in body]
        lines += ["REG[%d] = v%d" % (i, register[0])
                  for i, register in enumerate(self.registers)]
        return self._function("clock(IN, REG, cycles, rows)", lines)

    @staticmethod
    def _function(header, lines):
        source = "def %s:\n" % header + "".join(
            "    %s\n" % line for line in lines)
        namespace = {}
        exec(compile(source, "<circuit>", "exec"), namespace)
        return namespace[header.split("(")[0]]


class _Writer:
    """Turns expressions into lines of Python."""

    MAX_DEPTH = 30   # deeper expressions are split over temporaries

    def __init__(self, widths):
        self.widths = widths
        self.lines = []
        self.temporaries = 0

    def assign(self, target, expr, scope):
        code, _, _ = self._translate(expr, scope)
        self.lines.append("%s = %s" % (target, code))

    def _translate(self, expr, scope):
        """Return (code, width, nesting depth)."""
        code, width, depth = self._operation(expr, scope)
        if depth > self.MAX_DEPTH:
            return self._store(code), width, 0
        return code, width, depth

    def _store(self, code):
        self.temporaries += 1
        name = "t%d" % self.temporaries
        self.lines.append("%s = %s" % (name, code))
        return name

    def _operation(self, expr, scope):
        kind = expr[0]
        if kind == "ref":
            number = scope[(expr[1], expr[2])]
            return "v%d" % number, self.widths[number], 0
        if kind == "const":
            return str(expr[1]), expr[2], 0
        if kind == "index":
            _, ref, high, low = expr
            code, _, depth = self._translate(ref, scope)
            width = high - low + 1
            return ("((%s >> %d) & %d)" % (code, low, (1 << width) - 1),
                    width, depth + 1)
        if kind == "not":
            code, width, depth = self._translate(expr[1], scope)
            return "(%s ^ %d)" % (code, (1 << width) - 1), width, depth + 1
        if kind == "concat":
            code, width, depth = self._translate(expr[1][0], scope)
            for item in expr[1][1:]:
                other, more, other_depth = self._translate(item, scope)
                code = "((%s << %d) | %s)" % (code, more, other)
                width += more
                depth = max(depth, other_depth) + 1
                if depth > self.MAX_DEPTH:
                    code, depth = self._store(code), 0
            return code, width, depth
        if kind == "cond":
            condition, _, d1 = self._translate(expr[1], scope)
            then, width, d2 = self._translate(expr[2], scope)
            other, _, d3 = self._translate(expr[3], scope)
            return ("(%s if %s else %s)" % (then, condition, other),
                    width, max(d1, d2, d3) + 1)
        _, operator, left, right = expr
        a, width, d1 = self._translate(left, scope)
        b, _, d2 = self._translate(right, scope)
        depth = max(d1, d2) + 1
        if operator in ("+", "-"):
            code = "((%s %s %s) & %d)" % (a, operator, b, (1 << width) - 1)
            return code, width, depth
        if operator in ("&", "|", "^"):
            return "(%s %s %s)" % (a, operator, b), width, depth
        return "(1 if %s %s %s else 0)" % (a, operator, b), 1, depth


def build(top, by_name):
    circuit = Circuit()

    def instantiate(module, prefix):
        """Number the signals of an instance; return its scope."""
        scope = {}
        for signal in module.signals():
            number = scope[(None, signal.name)] = len(circuit.widths)
            circuit.widths.append(signal.width)
            circuit.paths[prefix + signal.name] = number
        for part in module.parts():
            child = by_name[part.module_name]
            inner = instantiate(child, prefix + part.label + ".")
            for name, expr in part.arguments:
                circuit.wiring[inner[(None, name)]] = (expr, scope)
            for output in child.signals("output"):
                scope[(part.label, output.name)] = inner[(None, output.name)]
        for signal in module.signals():
            number = scope[(None, signal.name)]
            if signal.kind == "reg":
                circuit.registers.append(
                    (number, signal.start, signal.expr, scope))
            elif signal.kind != "input":
                circuit.wiring[number] = (signal.expr, scope)
        return scope

    scope = instantiate(top, "")
    circuit.inputs = [(s.name, scope[(None, s.name)])
                      for s in top.signals("input")]
    circuit.outputs = [(s.name, scope[(None, s.name)])
                       for s in top.signals("output")]
    circuit.compile()
    return circuit
