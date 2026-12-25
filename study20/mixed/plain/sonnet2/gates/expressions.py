"""Parser for EXPR (see model.py for the result)."""
from lexer import BadLine
from model import COMPARISONS


def parse(stream):
    condition = _or(stream)
    if not stream.accept("?"):
        return condition
    then = parse(stream)
    stream.expect(":")
    return ("cond", condition, then, parse(stream))


def _chain(stream, operators, operand):
    """Left-grouping operators of one precedence level."""
    left = operand(stream)
    while True:
        for operator in operators:
            if stream.accept(operator):
                left = ("binary", operator, left, operand(stream))
                break
        else:
            return left


def _or(stream):
    return _chain(stream, ("|",), _xor)


def _xor(stream):
    return _chain(stream, ("^",), _and)


def _and(stream):
    return _chain(stream, ("&",), _comparison)


def _comparison(stream):
    left = _sum(stream)
    for operator in COMPARISONS:
        if stream.accept(operator):
            # Only one: a second comparison is left over and faults the line.
            return ("binary", operator, left, _sum(stream))
    return left


def _sum(stream):
    return _chain(stream, ("+", "-"), _unary)


def _unary(stream):
    if stream.accept("~"):
        return ("not", _unary(stream))
    return _primary(stream)


def _primary(stream):
    if stream.accept("("):
        inner = parse(stream)
        stream.expect(")")
        return inner
    if stream.accept("{"):
        items = [parse(stream)]
        while stream.accept(","):
            items.append(parse(stream))
        stream.expect("}")
        return ("concat", items)
    if not stream.at_end() and stream.tokens[stream.position][0] == "number":
        value = stream.number()
        width = stream.number() if stream.accept("'") else 1
        if not 1 <= width <= 64 or value >> width:
            raise BadLine
        return ("const", value, width)
    ref = ("ref", None, stream.name())
    if stream.accept("."):
        ref = ("ref", ref[2], stream.name())
    if not stream.accept("["):
        return ref
    high = low = stream.number()
    if stream.accept(":"):
        low = stream.number()
    stream.expect("]")
    return ("index", ref, high, low)
