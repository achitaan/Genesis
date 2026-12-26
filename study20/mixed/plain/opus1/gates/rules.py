"""The second stage of checking: names, bits and widths.

It also completes the design: every expression gets its width and every part
the module that it stands for."""
from design import (COMPARISONS, MAX_WIDTH, Binary, Choice, Constant, Invert,
                    Join, Part, Reference, Signal)
from errors import DesignError


class RuleError(Exception):
    """A statement breaks a rule."""


def check_rules(modules):
    """Raise DesignError for the lowest numbered line that breaks a rule."""
    faulty = []
    earlier = {}
    for module in modules:
        if module.name in earlier or not module.outputs:
            faulty.append(module.line)
        faulty += faulty_lines(module, earlier)
        earlier.setdefault(module.name, module)
    if faulty:
        raise DesignError(min(faulty))


def faulty_lines(module, earlier):
    """The lines inside a module that break a rule."""
    faulty = []
    names = {}
    # The order inside a line is that of the list, as sorting is stable.
    for item in sorted(module.signals + module.parts, key=lambda x: x.line):
        name = item.label if isinstance(item, Part) else item.name
        if name in names:
            faulty.append(item.line)
        names.setdefault(name, item)
    for part in module.parts:
        part.module = earlier.get(part.module_name)
    for part in module.parts:
        try:
            check_part(part, names)
        except RuleError:
            faulty.append(part.line)
    for signal in module.signals:
        try:
            if signal.value and width_of(signal.value, names) != signal.width:
                raise RuleError
        except RuleError:
            faulty.append(signal.line)
    return faulty


def check_part(part, names):
    if part.module is None:
        raise RuleError
    widths = {signal.name: signal.width for signal in part.module.inputs}
    if sorted(name for name, _ in part.inputs) != sorted(widths):
        raise RuleError
    for name, value in part.inputs:
        if width_of(value, names) != widths[name]:
            raise RuleError


def width_of(node, names):
    """Check an expression, set the widths in it and return its own."""
    if not isinstance(node, Constant):
        node.width = WIDTHS[type(node)](node, names)
    return node.width


def reference_width(node, names):
    if node.label is None:
        signal = names.get(node.name)
    else:
        part = names.get(node.label)
        if not isinstance(part, Part) or part.module is None:
            raise RuleError
        signal = next((s for s in part.module.outputs if s.name == node.name),
                      None)
    if not isinstance(signal, Signal):
        raise RuleError
    if node.bits is None:
        return signal.width
    high, low = node.bits
    if not low <= high < signal.width:
        raise RuleError
    return high - low + 1


def join_width(node, names):
    width = 0
    for item in node.items:
        width += width_of(item, names)
    if width > MAX_WIDTH:
        raise RuleError
    return width


def invert_width(node, names):
    return width_of(node.operand, names)


def same_width(left, right, names):
    width = width_of(left, names)
    if width_of(right, names) != width:
        raise RuleError
    return width


def binary_width(node, names):
    width = same_width(node.left, node.right, names)
    return 1 if node.operator in COMPARISONS else width


def choice_width(node, names):
    if width_of(node.condition, names) != 1:
        raise RuleError
    return same_width(node.if_one, node.if_zero, names)


WIDTHS = {
    Reference: reference_width,
    Join: join_width,
    Invert: invert_width,
    Binary: binary_width,
    Choice: choice_width,
}
