"""The design language: modules, how they are read and what they must obey."""
from expressions import parse_expression
from tokens import MAX_WIDTH, Cursor, Fault, split_line


class Declaration:
    def __init__(self, kind, name, width, line, start=0, expression=None):
        self.kind = kind
        self.name = name
        self.width = width
        self.line = line
        self.start = start
        self.expression = expression


class Use:
    def __init__(self, label, module_name, connections, line):
        self.label = label
        self.module_name = module_name
        self.connections = connections
        self.line = line
        self.module = None


class Module:
    def __init__(self, name, line):
        self.name = name
        self.line = line
        self.declarations = []
        self.uses = []

    def ports(self, kind):
        return [d for d in self.declarations if d.kind == kind]


def read_design(text):
    """Read all modules; raises Fault for the first line that has a wrong form."""
    modules = []
    module = None
    for number, line in enumerate(text.split("\n"), 1):
        try:
            tokens = split_line(line)
            if not tokens:
                continue
            cursor = Cursor(tokens)
            keyword = cursor.name()
            if keyword == "module" and module is None:
                module = Module(cursor.name(), number)
            elif module is None:
                raise Fault
            elif keyword == "end":
                modules.append(module)
                module = None
            else:
                read_statement(module, keyword, cursor, number)
            cursor.finish()
        except Fault:
            raise Fault(number) from None
    if module is not None:
        raise Fault(module.line)
    if not modules:
        raise Fault(1)
    return modules


def read_statement(module, keyword, cursor, line):
    if keyword == "input":
        module.declarations.append(Declaration(keyword, *read_signal(cursor), line))
        while not cursor.at_end():
            module.declarations.append(Declaration(keyword, *read_signal(cursor), line))
    elif keyword in ("output", "wire", "reg"):
        name, width = read_signal(cursor)
        start = 0
        if keyword == "reg" and cursor.accept("@"):
            start = cursor.number(0, (1 << width) - 1)
        cursor.expect("=")
        module.declarations.append(
            Declaration(keyword, name, width, line, start, parse_expression(cursor)))
    elif keyword == "use":
        module.uses.append(read_use(cursor, line))
    else:
        raise Fault


def read_signal(cursor):
    name = cursor.name()
    width = cursor.number(1, MAX_WIDTH) if cursor.accept(":") else 1
    return name, width


def read_use(cursor, line):
    label = cursor.name()
    cursor.expect("=")
    module_name = cursor.name()
    connections = []
    cursor.expect("(")
    if not cursor.accept(")"):
        while True:
            port = cursor.name()
            cursor.expect("=")
            connections.append((port, parse_expression(cursor)))
            if not cursor.accept(","):
                break
        cursor.expect(")")
    return Use(label, module_name, connections, line)


def check_design(modules):
    """Check names and widths; raises Fault for the smallest faulty line."""
    known = {}
    faults = []
    for module in modules:
        if module.name in known:
            faults.append(module.line)
        faults += check_module(module, known)
        known.setdefault(module.name, module)
    if faults:
        raise Fault(min(faults))


def check_module(module, known):
    faults = []
    declared = {}
    named = sorted(module.declarations + module.uses, key=lambda item: item.line)
    for item in named:
        name = item.label if isinstance(item, Use) else item.name
        if name in declared:
            faults.append(item.line)
        else:
            declared[name] = item
    widths = {}
    for name, item in declared.items():
        if isinstance(item, Declaration):
            widths[name] = item.width
        elif item.module_name in known:
            for port in known[item.module_name].ports("output"):
                widths.setdefault((name, port.name), port.width)
    if not module.ports("output"):
        faults.append(module.line)
    faults += [item.line for item in module.declarations
               if item.expression and not fits(item.expression, widths, item.width)]
    for use in module.uses:
        use.module = known.get(use.module_name)
        if use.module is None or not connected(use, widths):
            faults.append(use.line)
    return faults


def fits(expression, widths, width):
    try:
        return expression.check(widths) == width
    except Fault:
        return False


def connected(use, widths):
    inputs = {port.name: port.width for port in use.module.ports("input")}
    if sorted(inputs) != sorted(port for port, _ in use.connections):
        return False
    return all(fits(expression, widths, inputs[port])
               for port, expression in use.connections)
