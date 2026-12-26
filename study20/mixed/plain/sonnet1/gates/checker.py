"""Stage 2: rules about names, bits and widths."""

from errors import DesignError

COMPARISONS = {"==", "!=", "<=", ">=", "<", ">"}


class RuleBroken(Exception):
    pass


def require(condition):
    if not condition:
        raise RuleBroken


def width_of(module, code):
    """The width of an expression of module; raises RuleBroken."""
    stack = []
    for operation in code:
        kind = operation[0]
        if kind == "ref":
            item = module.names.get(operation[1])
            require(item is not None and item.kind != "part")
            stack.append(item.width)
        elif kind == "part":
            part = module.names.get(operation[1])
            require(part is not None and part.kind == "part"
                    and part.module is not None)
            output = part.module.names.get(operation[2])
            require(output is not None and output.kind == "output")
            stack.append(output.width)
        elif kind == "slice":
            _, high, low = operation
            require(low <= high < stack[-1])
            stack[-1] = high - low + 1
        elif kind == "const":
            stack.append(operation[2])
        elif kind == "cat":
            total = sum(stack[-operation[1]:])
            require(total <= 64)
            del stack[-operation[1]:]
            stack.append(total)
        elif kind == "bin":
            right = stack.pop()
            require(stack[-1] == right)
            if operation[1] in COMPARISONS:
                stack[-1] = 1
        elif kind == "cond":
            no, yes, condition = stack.pop(), stack.pop(), stack.pop()
            require(condition == 1 and yes == no)
            stack.append(yes)
    return stack[0]


def check_part(module, part):
    require(part.module is not None)
    inputs = {s.name: s.width for s in part.module.signals("input")}
    given = [name for name, _ in part.arguments]
    require(sorted(given) == sorted(inputs))
    for name, code in part.arguments:
        require(width_of(module, code) == inputs[name])


def check_design(modules):
    """Check all modules; return them by name (the first one counts)."""
    faulty = []
    earlier = {}
    for module in modules:
        if module.name in earlier:
            faulty.append(module.line)
        if not module.signals("output"):
            faulty.append(module.line)
        for item in module.items:
            if item.name in module.names:
                faulty.append(item.line)
            else:
                module.names[item.name] = item
        for part in module.parts():
            part.module = earlier.get(part.module_name)
        for item in module.items:
            try:
                if item.kind == "part":
                    check_part(module, item)
                elif item.expr is not None:
                    require(width_of(module, item.expr) == item.width)
            except RuleBroken:
                faulty.append(item.line)
        earlier.setdefault(module.name, module)
    if faulty:
        raise DesignError(min(faulty))
    return earlier
