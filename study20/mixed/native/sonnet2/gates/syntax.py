"""Stage 1: the form of a design. Builds the modules and their statements."""
from errors import design_error
from lexer import Bad, Cursor, tokenize


class Expr:
    """A parsed expression.

    kind is "const", "signal", "~", "?", "{}" or a two-sided operator.
    """

    def __init__(self, kind, args):
        self.kind = kind
        self.args = args
        self.value = 0      # const
        self.width = 0      # const; set for all others by the rules
        self.label = ""     # signal of a part
        self.name = ""      # signal
        self.sliced = False
        self.high = 0
        self.low = 0


class Signal:
    def __init__(self, kind, name, width, line):
        self.kind = kind  # "input", "output", "wire" or "reg"
        self.name = name
        self.width = width
        self.line = line
        self.start = 0
        self.expr = None


class Part:
    def __init__(self, label, module_name, line):
        self.label = label
        self.module_name = module_name
        self.line = line
        self.arg_names = []
        self.arg_exprs = []
        self.module = None  # set by the rules


class Module:
    def __init__(self, name, line):
        self.name = name
        self.line = line
        self.end_line = 0
        self.items = []    # signals and parts in file order
        self.signals = []
        self.parts = []
        self.signal_by_name = {}  # the first of each name, set by the rules
        self.part_by_name = {}

    def inputs(self):
        return [s for s in self.signals if s.kind == "input"]

    def outputs(self):
        return [s for s in self.signals if s.kind == "output"]


def checked_width(value):
    if value < 1 or value > 64:
        raise Bad()
    return value


def parse_ternary(cursor):
    condition = parse_binary(cursor, 0)
    if not cursor.accept("?"):
        return condition
    first = parse_ternary(cursor)
    cursor.expect(":")
    second = parse_ternary(cursor)
    return Expr("?", [condition, first, second])


# From the least binding to the most binding.
LEVELS = (("|",), ("^",), ("&",), ("==", "!=", "<", "<=", ">", ">="), ("+", "-"))
COMPARISON_LEVEL = 3


def parse_binary(cursor, level):
    if level == len(LEVELS):
        return parse_unary(cursor)
    left = parse_binary(cursor, level + 1)
    while True:
        token = cursor.peek()
        if token.kind != "symbol" or token.text not in LEVELS[level]:
            return left
        cursor.expect(token.text)
        right = parse_binary(cursor, level + 1)
        left = Expr(token.text, [left, right])
        if level == COMPARISON_LEVEL:
            return left


def parse_unary(cursor):
    if cursor.accept("~"):
        return Expr("~", [parse_unary(cursor)])
    return parse_primary(cursor)


def parse_primary(cursor):
    token = cursor.peek()
    if token.kind == "number":
        value = cursor.number()
        width = 1
        if cursor.accept("'"):
            width = checked_width(cursor.number())
        if value >= 1 << width:
            raise Bad()
        expr = Expr("const", [])
        expr.value = value
        expr.width = width
        return expr
    if token.kind == "name":
        expr = Expr("signal", [])
        expr.name = cursor.name()
        if cursor.accept("."):
            expr.label = expr.name
            expr.name = cursor.name()
        if cursor.accept("["):
            expr.sliced = True
            expr.high = cursor.number()
            expr.low = expr.high
            if cursor.accept(":"):
                expr.low = cursor.number()
            cursor.expect("]")
        return expr
    if cursor.accept("("):
        inner = parse_ternary(cursor)
        cursor.expect(")")
        return inner
    cursor.expect("{")
    items = [parse_ternary(cursor)]
    while cursor.accept(","):
        items.append(parse_ternary(cursor))
    cursor.expect("}")
    return Expr("{}", items)


def parse_width(cursor):
    if cursor.accept(":"):
        return checked_width(cursor.number())
    return 1


def add_signal(module, signal):
    module.signals.append(signal)
    module.items.append(signal)


def parse_statement(cursor, keyword, module, line):
    if keyword == "input":
        while True:
            name = cursor.name()
            width = parse_width(cursor)
            add_signal(module, Signal("input", name, width, line))
            if cursor.done():
                return
    elif keyword == "output" or keyword == "wire" or keyword == "reg":
        name = cursor.name()
        signal = Signal(keyword, name, parse_width(cursor), line)
        if keyword == "reg" and cursor.accept("@"):
            signal.start = cursor.number()
            if signal.start >= 1 << signal.width:
                raise Bad()
        cursor.expect("=")
        signal.expr = parse_ternary(cursor)
        cursor.finish()
        add_signal(module, signal)
    elif keyword == "use":
        label = cursor.name()
        cursor.expect("=")
        part = Part(label, cursor.name(), line)
        cursor.expect("(")
        if not cursor.accept(")"):
            while True:
                part.arg_names.append(cursor.name())
                cursor.expect("=")
                part.arg_exprs.append(parse_ternary(cursor))
                if not cursor.accept(","):
                    break
            cursor.expect(")")
        cursor.finish()
        module.parts.append(part)
        module.items.append(part)
    else:
        raise Bad()


def parse_design(text):
    modules = []
    current = None
    line = 0
    for source in text.split("\n"):
        line += 1
        try:
            tokens = tokenize(source)
            if len(tokens) == 0:
                continue
            cursor = Cursor(tokens)
            keyword = cursor.name()
            if current is None:
                if keyword != "module":
                    raise Bad()
                current = Module(cursor.name(), line)
                cursor.finish()
            elif keyword == "end":
                cursor.finish()
                current.end_line = line
                modules.append(current)
                current = None
            else:
                parse_statement(cursor, keyword, current, line)
        except Bad:
            design_error(line)
    if current is not None:
        design_error(current.line)
    if len(modules) == 0:
        design_error(1)
    return modules
