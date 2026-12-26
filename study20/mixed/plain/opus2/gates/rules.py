"""Checks names, bits and widths (stage 2 of the errors) and connects parts with modules."""

from design import MAX_WIDTH, OUTPUT, Binary, Choice, Concat, Constant, Invert, Part, Ref, Signal
from errors import DesignError
from parser import COMPARISONS


class RuleBroken(Exception):
    """The expression breaks a rule."""


def check_rules(modules):
    """Raise DesignError for the lowest line that breaks a rule."""
    faulty = []
    known = {}  # name -> first module with it, for those that have ended
    for module in modules:
        if module.name in known:
            faulty.append(module.line)
        for part in module.parts:
            part.module = known.get(part.module_name)
        faulty += faulty_lines(module)
        known.setdefault(module.name, module)
    if faulty:
        raise DesignError(min(faulty))


def faulty_lines(module):
    if not module.outputs:
        yield module.line
    for item in module.items:
        if module.names[item.name] is not item:
            yield item.line
        try:
            if isinstance(item, Part):
                check_part(module, item)
            elif item.expr is not None:
                check_width(module, item.expr, item.width)
        except RuleBroken:
            yield item.line


def check_part(module, part):
    if part.module is None:
        raise RuleBroken
    widths = {signal.name: signal.width for signal in part.module.inputs}
    given = [name for name, _ in part.inputs]
    if sorted(given) != sorted(widths):
        raise RuleBroken
    for name, expr in part.inputs:
        check_width(module, expr, widths[name])


def check_width(module, expr, width):
    if width_of(module, expr) != width:
        raise RuleBroken


def resolve(module, ref):
    """The Signal that a Ref in an expression of the module means."""
    if ref.label is None:
        signal = module.names.get(ref.name)
    else:
        part = module.names.get(ref.label)
        if not isinstance(part, Part) or part.module is None:
            raise RuleBroken
        signal = part.module.names.get(ref.name)
        if isinstance(signal, Signal) and signal.kind != OUTPUT:
            raise RuleBroken
    if not isinstance(signal, Signal):
        raise RuleBroken
    return signal


def width_of(module, expr):
    if isinstance(expr, Ref):
        return resolve(module, expr).width
    if isinstance(expr, Constant):
        return expr.width
    if isinstance(expr, Invert):
        return width_of(module, expr.operand)
    if isinstance(expr, Concat):
        width = sum(width_of(module, part) for part in expr.parts)
        if width > MAX_WIDTH:
            raise RuleBroken
        return width
    if isinstance(expr, Binary):
        width = width_of(module, expr.left)
        check_width(module, expr.right, width)
        return 1 if expr.operator in COMPARISONS else width
    if isinstance(expr, Choice):
        check_width(module, expr.condition, 1)
        width = width_of(module, expr.if_true)
        check_width(module, expr.if_false, width)
        return width
    # a Slice
    if not width_of(module, expr.ref) > expr.high >= expr.low:
        raise RuleBroken
    return expr.high - expr.low + 1
