"""Stage 2 of checking a design: names, bits and widths."""

from errors import DesignError, SyntaxFault
from model import Module, Op, Part, Signal


def index_names(module: Module, faults: list[int]) -> None:
    """Signals and parts share their names; the first of a name counts."""
    lines: list[tuple[int, int, str]] = []
    for i in range(len(module.signals)):
        lines.append((module.signals[i].line, i, "signal"))
    for i in range(len(module.parts)):
        lines.append((module.parts[i].line, i, "part"))
    for line, i, what in sorted(lines):
        name = module.signals[i].name if what == "signal" else module.parts[i].label
        if name in module.signal_named or name in module.part_named:
            faults.append(line)
        elif what == "signal":
            module.signal_named[name] = module.signals[i]
        else:
            module.part_named[name] = module.parts[i]


def find_signal(op: Op, module: Module, used: dict[str, Module]) -> Signal:
    if op.label == "":
        if op.name not in module.signal_named:
            raise SyntaxFault()
        return module.signal_named[op.name]
    if op.label not in used:
        raise SyntaxFault()
    child = used[op.label]
    if op.name not in child.signal_named:
        raise SyntaxFault()
    signal = child.signal_named[op.name]
    if signal.kind != "output":
        raise SyntaxFault()
    return signal


def signal_width(op: Op, module: Module, used: dict[str, Module]) -> int:
    width = find_signal(op, module, used).width
    if op.high < 0:
        return width
    if op.high < op.low or op.high >= width:
        raise SyntaxFault()
    return op.high - op.low + 1


def expression_width(code: list[Op], module: Module, used: dict[str, Module]) -> int:
    stack: list[int] = []
    for op in code:
        if op.kind == "signal":
            stack.append(signal_width(op, module, used))
        elif op.kind == "const":
            stack.append(op.width)
        elif op.kind == "cat":
            total = 0
            for _ in range(op.count):
                total += stack.pop()
            if total > 64:
                raise SyntaxFault()
            stack.append(total)
        elif op.kind == "~":
            continue
        else:
            right = stack.pop()
            left = stack.pop()
            if left != right:
                raise SyntaxFault()
            if op.kind == "?":
                if stack.pop() != 1:
                    raise SyntaxFault()
                stack.append(left)
            elif op.kind in ["==", "!=", "<", "<=", ">", ">="]:
                stack.append(1)
            else:
                stack.append(left)
    return stack[0]


def fits(code: list[Op], width: int, module: Module, used: dict[str, Module]) -> bool:
    try:
        return expression_width(code, module, used) == width
    except SyntaxFault:
        return False


def part_is_right(part: Part, module: Module, used: dict[str, Module],
                  child: Module) -> bool:
    inputs: dict[str, int] = {}
    for signal in child.of_kind("input"):
        if child.signal_named[signal.name].kind == "input":
            inputs[signal.name] = child.signal_named[signal.name].width
    given: set[str] = set()
    for argument in part.arguments:
        if argument.name not in inputs or argument.name in given:
            return False
        given.add(argument.name)
        if not fits(argument.code, inputs[argument.name], module, used):
            return False
    return len(given) == len(inputs)


def check_module(module: Module, earlier: dict[str, Module], faults: list[int]) -> None:
    index_names(module, faults)
    if len(module.of_kind("output")) == 0:
        faults.append(module.line)
    # The module behind each label, for the first part of that label.
    used: dict[str, Module] = {}
    for label in module.part_named:
        part = module.part_named[label]
        if part.module_name in earlier:
            used[label] = earlier[part.module_name]
    for signal in module.signals:
        if signal.kind != "input" and not fits(signal.code, signal.width, module, used):
            faults.append(signal.line)
    for part in module.parts:
        if part.module_name not in earlier:
            faults.append(part.line)
        elif not part_is_right(part, module, used, earlier[part.module_name]):
            faults.append(part.line)


def check_rules(modules: list[Module]) -> dict[str, Module]:
    """Checks every module and returns them by name."""
    faults: list[int] = []
    named: dict[str, Module] = {}
    for module in modules:
        check_module(module, named, faults)
        if module.name in named:
            faults.append(module.line)
        else:
            named[module.name] = module
    if len(faults) > 0:
        raise DesignError(min(faults))
    return named
