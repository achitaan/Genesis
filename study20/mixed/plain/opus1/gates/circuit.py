"""The chosen module with all its parts, taken apart into single signals.

To be fast in long runs, the circuit is translated into Python functions in
which every signal is a local variable."""
from dataclasses import dataclass
from graphlib import TopologicalSorter
from itertools import product

from design import (COMPARISONS, REG, Binary, Choice, Constant, Invert,
                    Join, Reference, references)

MAX_NESTING = 25      # of expressions in the Python code


@dataclass
class FlatSignal:
    """A signal somewhere in the circuit."""
    kind: str
    width: int
    variable: str           # its name in the Python code
    value: object = None    # its expression; None for inputs of the circuit
    scope: str = ""         # what precedes the names in the expression
    start: int = 0


class Circuit:
    def __init__(self, module):
        self.module = module
        self.signals = {}          # by path, as in `u1.u2.t`
        self._flatten(module, "")
        self.registers = [s for s in self.signals.values() if s.kind == REG]
        self.input_names = [s.name for s in module.inputs]
        self.output_names = [s.name for s in module.outputs]
        self._settling = self._settling_code()
        self._read_all = self._compile(self._reading_code(self.signals))

    def _flatten(self, module, scope, part=None, part_scope=""):
        given = dict(part.inputs) if part else {}
        for signal in module.signals:
            flat = FlatSignal(signal.kind, signal.width,
                              f"v{len(self.signals)}", signal.value, scope,
                              signal.start)
            if signal.name in given:
                flat.value, flat.scope = given[signal.name], part_scope
            self.signals[scope + signal.name] = flat
        for inner in module.parts:
            self._flatten(inner.module, f"{scope}{inner.label}.", inner, scope)

    # ------------------------------------------------------- calculating

    def start_values(self):
        """The values that the registers hold at first."""
        return [register.start for register in self.registers]

    def values(self, inputs, registers):
        """The present values of all signals, by path."""
        return dict(zip(self.signals, self._read_all(inputs, registers)))

    def truth_table(self):
        names = self.input_names + self.output_names
        read = self._compile(self._reading_code(names))
        ranges = [range(1 << s.width) for s in self.module.inputs]
        return [read(inputs, []) for inputs in product(*ranges)]

    def clock(self, watched):
        """Return a function (cycles, inputs, registers, record) that runs
        clock cycles, calls `record` in each with the tuple of the watched
        values and returns the new values of the registers."""
        code = []
        next_values = [self._expression(register, code)
                       for register in self.registers]
        body = [*self._settling, *code,
                f"record({self._tuple(watched)})",
                f"{self._register_list()} = [{', '.join(next_values)}]"]
        return self._compile([
            "def function(cycles, inputs, registers, record):",
            *self._unpacking(),
            " for _ in range(cycles):",
            *("  " + line for line in body),
            f" return {self._register_list()}"])

    # ------------------------------------------------------- translating

    @staticmethod
    def _compile(lines):
        names = {}
        exec("\n".join(lines), names)
        return names["function"]

    def _tuple(self, paths):
        return "(%s)" % "".join(self.signals[p].variable + ", " for p in paths)

    def _register_list(self):
        return "[%s]" % ", ".join(r.variable for r in self.registers)

    def _unpacking(self):
        inputs = ", ".join(self.signals[n].variable for n in self.input_names)
        return [f" [{inputs}] = inputs",
                f" {self._register_list()} = registers"]

    def _reading_code(self, paths):
        return ["def function(inputs, registers):",
                *self._unpacking(),
                *(" " + line for line in self._settling),
                f" return {self._tuple(paths) if paths else '()'}"]

    def _settling_code(self):
        """Assignments to all signals but registers and inputs, in an order
        in which everything is known when it is used."""
        needs = {}
        for path, signal in self.signals.items():
            fixed = signal.kind == REG or signal.value is None
            needs[path] = [] if fixed else [
                signal.scope + name for name in references(signal.value)]
        code = []
        for path in TopologicalSorter(needs).static_order():
            signal = self.signals[path]
            if signal.kind != REG and signal.value is not None:
                text = self._expression(signal, code)
                code.append(f"{signal.variable} = {text}")
        return code

    def _expression(self, signal, code):
        return self._translate(signal.value, signal.scope, code)[0]

    def _translate(self, node, scope, code):
        """Return the Python expression for a node and its nesting. Lines to
        be run before it are added to `code`: Python limits the nesting, so
        inner parts of large expressions get variables of their own."""
        def inner(child):
            nonlocal nesting
            text, depth = self._translate(child, scope, code)
            nesting = max(nesting, depth + 1)
            return text

        nesting = 0
        mask = (1 << node.width) - 1
        match node:
            case Constant():
                text = str(node.value)
            case Reference():
                text = self.signals[scope + node.path].variable
                if node.bits:
                    text = f"({text} >> {node.bits[1]} & {mask})"
            case Join():
                shift = node.width
                terms = []
                for item in node.items:
                    shift -= item.width
                    terms.append(f"{inner(item)} << {shift}")
                text = f"({' | '.join(terms)})"
            case Invert():
                text = f"({inner(node.operand)} ^ {mask})"
            case Binary():
                text = f"({inner(node.left)} {node.operator} {inner(node.right)})"
                if node.operator in COMPARISONS:
                    text = f"(+{text})"      # turns True into 1
                elif node.operator in "+-":
                    text = f"({text} & {mask})"
            case Choice():
                text = (f"({inner(node.if_one)} if {inner(node.condition)}"
                        f" else {inner(node.if_zero)})")
        if nesting > MAX_NESTING:
            variable = f"t{len(code)}"
            code.append(f"{variable} = {text}")
            return variable, 0
        return text, nesting
