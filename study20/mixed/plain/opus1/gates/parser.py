"""Reads a design: the first stage, which finds errors of form."""
from design import (COMPARISONS, INPUT, MAX_WIDTH, OUTPUT, REG, WIRE, Binary,
                    Choice, Constant, Invert, Join, Module, Part, Reference,
                    Signal)
from errors import DesignError
from lexer import NAME, NUMBER, FormError, statements

# Two-sided operators, the higher the number the more binding.
BINDING = {"|": 1, "^": 2, "&": 3, "+": 5, "-": 5}
BINDING.update(dict.fromkeys(COMPARISONS, 4))


def parse_design(text):
    """Return the modules in order, or raise DesignError."""
    modules = []
    current = None
    for line, tokens in statements(text):
        try:
            if tokens is None:
                raise FormError
            keyword = tokens.name()
            if (keyword == "module") == (current is not None):
                raise FormError
            if keyword == "module":
                current = Module(tokens.name(), line)
                modules.append(current)
            elif keyword == "end":
                current = None
            elif keyword in STATEMENTS:
                STATEMENTS[keyword](tokens, current, line)
            else:
                raise FormError
            tokens.expect_end()
        except FormError:
            raise DesignError(line) from None
    if current is not None:
        raise DesignError(current.line)
    if not modules:
        raise DesignError(1)
    return modules


# ---------------------------------------------------------- statements

def parse_width(tokens):
    width = tokens.number()
    if not 1 <= width <= MAX_WIDTH:
        raise FormError
    return width


def parse_declaration(tokens):
    """NAME[:WIDTH]"""
    name = tokens.name()
    return name, parse_width(tokens) if tokens.accept(":") else 1


def parse_inputs(tokens, module, line):
    while True:
        name, width = parse_declaration(tokens)
        module.signals.append(Signal(INPUT, name, width, line))
        if tokens.at_end():
            break


def signal_parser(kind):
    def parse(tokens, module, line):
        name, width = parse_declaration(tokens)
        start = 0
        if kind == REG and tokens.accept("@"):
            start = tokens.number()
            if start >> width:
                raise FormError
        tokens.expect("=")
        value = parse_expression(tokens)
        module.signals.append(Signal(kind, name, width, line, value, start))
    return parse


def parse_use(tokens, module, line):
    label = tokens.name()
    tokens.expect("=")
    module_name = tokens.name()
    tokens.expect("(")
    inputs = []
    if not tokens.accept(")"):
        while True:
            name = tokens.name()
            tokens.expect("=")
            inputs.append((name, parse_expression(tokens)))
            if not tokens.accept(","):
                break
        tokens.expect(")")
    module.parts.append(Part(label, module_name, inputs, line))


STATEMENTS = {
    "input": parse_inputs,
    "output": signal_parser(OUTPUT),
    "wire": signal_parser(WIRE),
    "reg": signal_parser(REG),
    "use": parse_use,
}


# --------------------------------------------------------- expressions

def parse_expression(tokens):
    condition = parse_binary(tokens, 1)
    if not tokens.accept("?"):
        return condition
    if_one = parse_expression(tokens)
    tokens.expect(":")
    return Choice(condition, if_one, parse_expression(tokens))


def parse_binary(tokens, least):
    """An expression with two-sided operators that bind at least so much."""
    left = parse_operand(tokens)
    while BINDING.get(tokens.symbol(), 0) >= least:
        operator = tokens.symbol()
        tokens.skip()
        right = parse_binary(tokens, BINDING[operator] + 1)
        left = Binary(operator, left, right)
        if operator in COMPARISONS and tokens.symbol() in COMPARISONS:
            raise FormError
    return left


def parse_operand(tokens):
    if tokens.accept("~"):
        return Invert(parse_operand(tokens))
    if tokens.accept("("):
        inner = parse_expression(tokens)
        tokens.expect(")")
        return inner
    if tokens.accept("{"):
        items = [parse_expression(tokens)]
        while tokens.accept(","):
            items.append(parse_expression(tokens))
        tokens.expect("}")
        return Join(items)
    if tokens.at(NUMBER):
        return parse_constant(tokens)
    if tokens.at(NAME):
        return parse_reference(tokens)
    raise FormError


def parse_constant(tokens):
    value = tokens.number()
    width = parse_width(tokens) if tokens.accept("'") else 1
    if value >> width:
        raise FormError
    return Constant(value, width)


def parse_reference(tokens):
    label, name = None, tokens.name()
    if tokens.accept("."):
        label, name = name, tokens.name()
    bits = None
    if tokens.accept("["):
        high = low = tokens.number()
        if tokens.accept(":"):
            low = tokens.number()
        tokens.expect("]")
        bits = high, low
    return Reference(label, name, bits)
