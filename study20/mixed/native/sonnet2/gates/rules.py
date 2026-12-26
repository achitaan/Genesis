"""Stage 2: names, parts and widths. Reports the lowest faulty line."""
from errors import design_error
from lexer import Bad
from syntax import Signal


def require(condition):
    if not condition:
        raise Bad()


def width_of(module, expr):
    """Checks an expression of the module, stores and returns its width."""
    kind = expr.kind
    if kind == "const":
        return expr.width
    if kind == "signal":
        width = signal_width(module, expr)
    else:
        widths = [width_of(module, arg) for arg in expr.args]
        if kind == "~":
            width = widths[0]
        elif kind == "?":
            require(widths[0] == 1 and widths[1] == widths[2])
            width = widths[1]
        elif kind == "{}":
            width = sum(widths)
            require(width <= 64)
        else:
            require(widths[0] == widths[1])
            width = widths[0]
            if kind in ("==", "!=", "<", "<=", ">", ">="):
                width = 1
    expr.width = width
    return width


def signal_width(module, expr):
    if expr.label == "":
        require(expr.name in module.signal_by_name)
        width = module.signal_by_name[expr.name].width
    else:
        require(expr.label in module.part_by_name)
        inner = module.part_by_name[expr.label].module
        require(inner is not None)
        require(expr.name in inner.signal_by_name)
        target = inner.signal_by_name[expr.name]
        require(target.kind == "output")
        width = target.width
    if expr.sliced:
        require(width > expr.high >= expr.low)
        width = expr.high - expr.low + 1
    return width


def check_part(module, part):
    inner = part.module
    require(inner is not None)
    inputs = {}
    for signal in inner.inputs():
        if inner.signal_by_name[signal.name] is signal:
            inputs[signal.name] = signal.width
    given = set()
    for i in range(len(part.arg_names)):
        name = part.arg_names[i]
        require(name in inputs and name not in given)
        given.add(name)
        require(width_of(module, part.arg_exprs[i]) == inputs[name])
    require(len(given) == len(inputs))


def declare(module, modules_by_name, faulty):
    """Enters the names of a module, so that statements may use later ones."""
    for item in module.items:
        if isinstance(item, Signal):
            name = item.name
        else:
            name = item.label
        if name in module.signal_by_name or name in module.part_by_name:
            faulty.append(item.line)
        elif isinstance(item, Signal):
            module.signal_by_name[name] = item
        else:
            module.part_by_name[name] = item
    for part in module.parts:
        if part.module_name in modules_by_name:
            inner = modules_by_name[part.module_name]
            if inner.end_line < part.line:
                part.module = inner


def check_design(modules):
    faulty = []
    modules_by_name = {}
    for module in modules:
        if module.name in modules_by_name:
            faulty.append(module.line)
        else:
            modules_by_name[module.name] = module
    for module in modules:
        declare(module, modules_by_name, faulty)
        if len(module.outputs()) == 0:
            faulty.append(module.line)
        for signal in module.signals:
            if signal.expr is not None:
                try:
                    require(width_of(module, signal.expr) == signal.width)
                except Bad:
                    faulty.append(signal.line)
        for part in module.parts:
            try:
                check_part(module, part)
            except Bad:
                faulty.append(part.line)
    if len(faulty) > 0:
        design_error(min(faulty))
    return modules_by_name
