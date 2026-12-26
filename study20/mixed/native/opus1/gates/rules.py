"""Stage 2 of a design: names, bits and widths."""
from design import (CHOOSE, COMPARISONS, CONST, INPUT, JOIN, NOT, OUTPUT, SIGNAL, SLICE,
                    Module, Op, Part)
from errors import DesignError
from lexer import MAX_WIDTH


class BrokenRule(Exception):
    """An expression or part breaks a rule."""


def signal_width(op: Op, module: Module, earlier: dict[str, Module]) -> int:
    if op.label == "":
        if op.name not in module.signal_named:
            raise BrokenRule()
        return module.signal_named[op.name].width
    if op.label not in module.part_named:
        raise BrokenRule()
    part = module.part_named[op.label]
    if part.module_name not in earlier:
        raise BrokenRule()
    inner = earlier[part.module_name]
    if op.name not in inner.signal_named:
        raise BrokenRule()
    signal = inner.signal_named[op.name]
    if signal.kind != OUTPUT:
        raise BrokenRule()
    return signal.width


def expr_width(expr: list[Op], module: Module, earlier: dict[str, Module]) -> int:
    widths: list[int] = []
    for op in expr:
        if op.kind == SIGNAL:
            widths.append(signal_width(op, module, earlier))
        elif op.kind == CONST:
            widths.append(op.second)
        elif op.kind == SLICE:
            width = widths.pop()
            if op.first >= width or op.second > op.first:
                raise BrokenRule()
            widths.append(op.first - op.second + 1)
        elif op.kind == NOT:
            pass
        elif op.kind == JOIN:
            low = widths.pop()
            high = widths.pop()
            if low + high > MAX_WIDTH:
                raise BrokenRule()
            widths.append(low + high)
        else:
            right = widths.pop()
            left = widths.pop()
            if left != right:
                raise BrokenRule()
            if op.kind == CHOOSE:
                condition = widths.pop()
                if condition != 1:
                    raise BrokenRule()
                widths.append(left)
            elif op.kind in COMPARISONS:
                widths.append(1)
            else:
                widths.append(left)
    return widths.pop()


def check_part(part: Part, module: Module, earlier: dict[str, Module]) -> None:
    if part.module_name not in earlier:
        raise BrokenRule()
    inner = earlier[part.module_name]
    given: set[str] = set()
    for connection in part.connections:
        name = connection.name
        if name in given or name not in inner.signal_named:
            raise BrokenRule()
        signal = inner.signal_named[name]
        if signal.kind != INPUT:
            raise BrokenRule()
        if expr_width(connection.expr, module, earlier) != signal.width:
            raise BrokenRule()
        given.add(name)
    if len(given) != len(inner.of_kind(INPUT)):
        raise BrokenRule()


def broken_lines(module: Module, earlier: dict[str, Module]) -> list[int]:
    lines: list[int] = []
    for line in module.repeated_lines:
        lines.append(line)
    if module.name in earlier or len(module.of_kind(OUTPUT)) == 0:
        lines.append(module.line)
    for signal in module.signals:
        if signal.kind == INPUT:
            continue
        try:
            if expr_width(signal.expr, module, earlier) != signal.width:
                lines.append(signal.line)
        except BrokenRule:
            lines.append(signal.line)
    for part in module.parts:
        try:
            check_part(part, module, earlier)
        except BrokenRule:
            lines.append(part.line)
    return lines


def check_rules(modules: list[Module]) -> dict[str, Module]:
    """Returns the modules by name; a use may only name one that stands before it."""
    earlier: dict[str, Module] = {}
    for module in modules:
        lines = broken_lines(module, earlier)
        if len(lines) > 0:
            raise DesignError("in line " + str(min(lines)))
        earlier[module.name] = module
    return earlier
