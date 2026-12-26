"""Parses expressions (stage 1, form)."""
from errors import FormError
from lexer import NAME, NUMBER, TokenReader
from model import (CHOOSE, COMPARISONS, CONCAT, CONSTANT, INVERT, MAX_WIDTH, SIGNAL, SLICE, Expr)


def parse_width(reader: TokenReader) -> int:
    width = reader.number()
    if width < 1 or width > MAX_WIDTH:
        raise FormError()
    return width


def parse_expr(reader: TokenReader) -> Expr:
    condition = parse_or(reader)
    if not reader.accept("?"):
        return condition
    first = parse_expr(reader)
    reader.expect(":")
    second = parse_expr(reader)
    return Expr(CHOOSE, [condition, first, second])


def parse_or(reader: TokenReader) -> Expr:
    left = parse_xor(reader)
    while reader.accept("|"):
        right = parse_xor(reader)
        left = Expr("|", [left, right])
    return left


def parse_xor(reader: TokenReader) -> Expr:
    left = parse_and(reader)
    while reader.accept("^"):
        right = parse_and(reader)
        left = Expr("^", [left, right])
    return left


def parse_and(reader: TokenReader) -> Expr:
    left = parse_comparison(reader)
    while reader.accept("&"):
        right = parse_comparison(reader)
        left = Expr("&", [left, right])
    return left


def parse_comparison(reader: TokenReader) -> Expr:
    left = parse_sum(reader)
    operator = reader.symbol()
    if operator not in COMPARISONS:
        return left
    reader.skip()
    right = parse_sum(reader)
    if reader.symbol() in COMPARISONS:
        raise FormError()
    return Expr(operator, [left, right])


def parse_sum(reader: TokenReader) -> Expr:
    left = parse_inverted(reader)
    operator = reader.symbol()
    while operator == "+" or operator == "-":
        reader.skip()
        right = parse_inverted(reader)
        left = Expr(operator, [left, right])
        operator = reader.symbol()
    return left


def parse_inverted(reader: TokenReader) -> Expr:
    if reader.accept("~"):
        return Expr(INVERT, [parse_inverted(reader)])
    return parse_primary(reader)


def parse_primary(reader: TokenReader) -> Expr:
    if reader.accept("("):
        inner = parse_expr(reader)
        reader.expect(")")
        return inner
    if reader.accept("{"):
        parts = [parse_expr(reader)]
        while reader.accept(","):
            parts.append(parse_expr(reader))
        reader.expect("}")
        return Expr(CONCAT, parts)
    if reader.kind() == NUMBER:
        return parse_constant(reader)
    if reader.kind() == NAME:
        return parse_signal(reader)
    raise FormError()


def parse_constant(reader: TokenReader) -> Expr:
    constant = Expr(CONSTANT, [])
    constant.value = reader.number()
    constant.width = 1
    if reader.accept("'"):
        constant.width = parse_width(reader)
    if constant.value >= 1 << constant.width:
        raise FormError()
    return constant


def parse_signal(reader: TokenReader) -> Expr:
    signal = Expr(SIGNAL, [])
    signal.name = reader.name()
    if reader.accept("."):
        signal.label = signal.name
        signal.name = reader.name()
    if not reader.accept("["):
        return signal
    bits = Expr(SLICE, [signal])
    bits.high = reader.number()
    bits.low = bits.high
    if reader.accept(":"):
        bits.low = reader.number()
    reader.expect("]")
    return bits
