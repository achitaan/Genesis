"""Checks names, bits and widths of a parsed design (stage 2, rules)."""
from errors import DesignError
from model import (CHOOSE, COMPARISONS, CONCAT, CONSTANT, INPUT, INVERT, MAX_WIDTH, OUTPUT, SIGNAL,
                   SLICE, Design, Expr, Module, Part, Signal)


class RuleError(Exception):
    """An expression or a part breaks a rule."""


class ModuleChecker:
    """Checks one module; `earlier` has the modules that ended before it."""

    def __init__(self, module: Module, earlier: dict[str, Module]) -> None:
        self.module = module
        self.earlier = earlier
        self.signals: dict[str, Signal] = {}
        self.parts: dict[str, Part] = {}
        self.faulty = 0  # the lowest faulty line so far

    def report(self, line: int) -> None:
        if self.faulty == 0 or line < self.faulty:
            self.faulty = line

    def check(self) -> int:
        """The lowest faulty line, or 0."""
        if self.module.name in self.earlier or len(self.module.of_kind(OUTPUT)) == 0:
            self.report(self.module.line)
        self.collect_names()
        for signal in self.module.signals:
            if signal.kind == INPUT:
                continue
            try:
                if self.measure(signal.expr) != signal.width:
                    raise RuleError()
            except RuleError:
                self.report(signal.line)
        for part in self.module.parts:
            try:
                self.check_part(part)
            except RuleError:
                self.report(part.line)
        return self.faulty

    def collect_names(self) -> None:
        """Signals and parts share their names; the first one in the file has the name."""
        signals = self.module.signals
        parts = self.module.parts
        s = 0
        p = 0
        while s < len(signals) or p < len(parts):
            if p >= len(parts) or (s < len(signals) and signals[s].line < parts[p].line):
                signal = signals[s]
                s += 1
                if signal.name in self.signals or signal.name in self.parts:
                    self.report(signal.line)
                else:
                    self.signals[signal.name] = signal
            else:
                part = parts[p]
                p += 1
                if part.label in self.signals or part.label in self.parts:
                    self.report(part.line)
                else:
                    self.parts[part.label] = part

    def check_part(self, part: Part) -> None:
        if part.module not in self.earlier:
            raise RuleError()
        widths: dict[str, int] = {}
        for signal in self.earlier[part.module].of_kind(INPUT):
            widths[signal.name] = signal.width
        given: list[str] = []
        for connection in part.connections:
            if connection.name not in widths or connection.name in given:
                raise RuleError()
            given.append(connection.name)
            if self.measure(connection.expr) != widths[connection.name]:
                raise RuleError()
        if len(given) != len(widths):
            raise RuleError()

    def measure(self, expr: Expr) -> int:
        """Set the width of an expression and everything in it."""
        expr.width = self.find_width(expr)
        return expr.width

    def find_width(self, expr: Expr) -> int:
        if expr.kind == CONSTANT:
            return expr.width
        if expr.kind == SIGNAL:
            return self.signal_width(expr)
        widths = [self.measure(part) for part in expr.parts]
        if expr.kind == SLICE:
            if expr.high < expr.low or expr.high >= widths[0]:
                raise RuleError()
            return expr.high - expr.low + 1
        if expr.kind == CONCAT:
            total = sum(widths)
            if total > MAX_WIDTH:
                raise RuleError()
            return total
        if expr.kind == INVERT:
            return widths[0]
        if expr.kind == CHOOSE:
            if widths[0] != 1 or widths[1] != widths[2]:
                raise RuleError()
            return widths[1]
        if widths[0] != widths[1]:
            raise RuleError()
        if expr.kind in COMPARISONS:
            return 1
        return widths[0]

    def signal_width(self, expr: Expr) -> int:
        if expr.label == "":
            if expr.name not in self.signals:
                raise RuleError()
            return self.signals[expr.name].width
        if expr.label not in self.parts:
            raise RuleError()
        used = self.parts[expr.label].module
        if used not in self.earlier:
            raise RuleError()
        for signal in self.earlier[used].of_kind(OUTPUT):
            if signal.name == expr.name:
                return signal.width
        raise RuleError()


def check_rules(design: Design) -> None:
    """Raise a DesignError for the lowest numbered line that breaks a rule."""
    earlier: dict[str, Module] = {}
    for module in design.modules:
        faulty = ModuleChecker(module, earlier).check()
        if faulty > 0:
            raise DesignError(faulty)
        earlier[module.name] = module
