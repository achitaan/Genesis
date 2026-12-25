"""Reads design files: the form of statements and expressions (stage 1 of the errors)."""

from design import (INPUT, MAX_WIDTH, OUTPUT, REG, WIRE, Binary, Choice, Concat, Constant,
                    Invert, Module, Part, Ref, Signal, Slice)
from errors import DesignError
from lexer import NAME, NUMBER, LineError, TokenReader, tokenize

# Two-sided operators by level, the least binding first.
LEVELS = [("|",), ("^",), ("&",), ("==", "!=", "<", "<=", ">", ">="), ("+", "-")]
COMPARISONS = LEVELS[3]


def parse_design(lines):
    """Return the modules in order; raise DesignError for the first faulty line."""
    modules = []
    current = None
    for number, line in enumerate(lines, 1):
        try:
            tokens = tokenize(line)
            if not tokens:
                continue
            reader = TokenReader(tokens)
            word = reader.name()
            if word == "module":
                if current:
                    raise LineError
                current = Module(number, reader.name())
            elif not current:
                raise LineError
            elif word == "end":
                current.end_line = number
                modules.append(current)
                current = None
            else:
                parse_statement(current, number, word, reader)
            reader.finish()
        except LineError:
            raise DesignError(number) from None
    if current:
        raise DesignError(current.line)
    if not modules:
        raise DesignError(1)
    return modules


def parse_statement(module, line, word, reader):
    if word == INPUT:
        while True:
            name = reader.name()
            module.add(Signal(line, INPUT, name, parse_width(reader)))
            if reader.at_end():
                break
    elif word in (OUTPUT, WIRE, REG):
        name = reader.name()
        width = parse_width(reader)
        start = 0
        if word == REG and reader.accept("@"):
            start = reader.number()
            if start >> width:
                raise LineError
        reader.expect("=")
        module.add(Signal(line, word, name, width, parse_expr(reader), start))
    elif word == "use":
        label = reader.name()
        reader.expect("=")
        module.add(Part(line, label, reader.name(), parse_part_inputs(reader)))
    else:
        raise LineError


def parse_part_inputs(reader):
    reader.expect("(")
    inputs = []
    if reader.accept(")"):
        return inputs
    while True:
        name = reader.name()
        reader.expect("=")
        inputs.append((name, parse_expr(reader)))
        if not reader.accept(","):
            break
    reader.expect(")")
    return inputs


def width_number(reader):
    width = reader.number()
    if not 1 <= width <= MAX_WIDTH:
        raise LineError
    return width


def parse_width(reader):
    return width_number(reader) if reader.accept(":") else 1


def parse_expr(reader):
    condition = parse_level(reader, 0)
    if not reader.accept("?"):
        return condition
    if_true = parse_expr(reader)
    reader.expect(":")
    return Choice(condition, if_true, parse_expr(reader))


def parse_level(reader, level):
    if level == len(LEVELS):
        return parse_operand(reader)
    operators = LEVELS[level]
    left = parse_level(reader, level + 1)
    while operator := reader.accept(*operators):
        left = Binary(operator, left, parse_level(reader, level + 1))
        if operators is COMPARISONS:
            break  # a second comparison is then an unexpected symbol
    return left


def parse_operand(reader):
    if reader.accept("~"):
        return Invert(parse_operand(reader))
    if reader.accept("("):
        expr = parse_expr(reader)
        reader.expect(")")
        return expr
    if reader.accept("{"):
        parts = [parse_expr(reader)]
        while reader.accept(","):
            parts.append(parse_expr(reader))
        reader.expect("}")
        return Concat(parts)
    if reader.next_is(NUMBER):
        value = reader.number()
        width = width_number(reader) if reader.accept("'") else 1
        if value >> width:
            raise LineError
        return Constant(value, width)
    if reader.next_is(NAME):
        return parse_signal(reader)
    raise LineError


def parse_signal(reader):
    ref = Ref(None, reader.name())
    if reader.accept("."):
        ref = Ref(ref.name, reader.name())
    if not reader.accept("["):
        return ref
    high = low = reader.number()
    if reader.accept(":"):
        low = reader.number()
    reader.expect("]")
    return Slice(ref, high, low)
