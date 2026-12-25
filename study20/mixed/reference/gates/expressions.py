"""Expression trees: parsing, width rules and translation to Python."""
from tokens import MAX_WIDTH, Fault

COMPARISONS = ("==", "!=", "<", "<=", ">", ">=")


class Literal:
    def __init__(self, value, width):
        self.value = value
        self.width = width

    def check(self, widths):
        return self.width

    def keys(self):
        return set()

    def code(self, slot_of):
        return str(self.value)


class Signal:
    """A signal, or bits high..low of it. The key is a name or (label, port)."""

    def __init__(self, key, high=None, low=None):
        self.key = key
        self.high = high
        self.low = low
        self.width = None

    def check(self, widths):
        if self.key not in widths:
            raise Fault
        self.width = widths[self.key]
        if self.high is not None:
            if not self.low <= self.high < self.width:
                raise Fault
            self.width = self.high - self.low + 1
        return self.width

    def keys(self):
        return {self.key}

    def code(self, slot_of):
        value = f"v[{slot_of(self.key)}]"
        if self.high is None:
            return value
        return f"({value} >> {self.low} & {(1 << self.width) - 1})"


class Operation:
    """An operator applied to operands; `{}` joins them."""

    def __init__(self, symbol, *operands):
        self.symbol = symbol
        self.operands = operands
        self.width = None

    def check(self, widths):
        found = [operand.check(widths) for operand in self.operands]
        if self.symbol == "{}":
            self.width = sum(found)
            if self.width > MAX_WIDTH:
                raise Fault
            return self.width
        if self.symbol == "?" and found.pop(0) != 1:
            raise Fault
        if len(set(found)) != 1:
            raise Fault
        self.width = 1 if self.symbol in COMPARISONS else found[0]
        return self.width

    def keys(self):
        """The signals that the value depends on."""
        return set().union(*(operand.keys() for operand in self.operands))

    def code(self, slot_of):
        parts = [operand.code(slot_of) for operand in self.operands]
        mask = (1 << self.width) - 1
        if self.symbol == "~":
            return f"({parts[0]} ^ {mask})"
        if self.symbol == "?":
            return f"({parts[1]} if {parts[0]} else {parts[2]})"
        if self.symbol == "{}":
            shift, shifted = self.width, []
            for part, operand in zip(parts, self.operands):
                shift -= operand.width
                shifted.append(f"{part} << {shift}")
            return f"({' | '.join(shifted)})"
        text = f"({parts[0]} {self.symbol} {parts[1]})"
        if self.symbol in ("+", "-"):
            return f"({text} & {mask})"
        return f"(1 if {text} else 0)" if self.symbol in COMPARISONS else text


def parse_expression(cursor):
    test = parse_binary(cursor, 0)
    if not cursor.accept("?"):
        return test
    yes = parse_expression(cursor)
    cursor.expect(":")
    return Operation("?", test, yes, parse_expression(cursor))


LEVELS = [("|",), ("^",), ("&",), COMPARISONS, ("+", "-")]


def parse_binary(cursor, level):
    if level == len(LEVELS):
        return parse_operand(cursor)
    symbols = LEVELS[level]
    left = parse_binary(cursor, level + 1)
    while symbol := cursor.accept(*symbols):
        left = Operation(symbol, left, parse_binary(cursor, level + 1))
        if symbol in COMPARISONS:
            break
    return left


def parse_operand(cursor):
    if cursor.accept("~"):
        return Operation("~", parse_operand(cursor))
    if cursor.accept("("):
        inner = parse_expression(cursor)
        cursor.expect(")")
        return inner
    if cursor.accept("{"):
        items = [parse_expression(cursor)]
        while cursor.accept(","):
            items.append(parse_expression(cursor))
        cursor.expect("}")
        return Operation("{}", *items)
    if cursor.peek()[0] == "number":
        return parse_literal(cursor)
    return parse_signal(cursor)


def parse_literal(cursor):
    value = cursor.number()
    width = cursor.number(1, MAX_WIDTH) if cursor.accept("'") else 1
    if value >> width:
        raise Fault
    return Literal(value, width)


def parse_signal(cursor):
    key = cursor.name()
    if cursor.accept("."):
        key = (key, cursor.name())
    if not cursor.accept("["):
        return Signal(key)
    high = low = cursor.number()
    if cursor.accept(":"):
        low = cursor.number()
    cursor.expect("]")
    return Signal(key, high, low)
