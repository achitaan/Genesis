"""Turning a query into a function of (issue, issues).

    or_expr  = and_expr {"or" and_expr}
    and_expr = unary {"and" unary}
    unary    = "not" unary | "(" or_expr ")" | FIELD OP VALUE
"""
from ..errors import UsageError
from .fields import comparison
from .lexer import tokens

_MAX_DEPTH = 200


class _Parser:
    def __init__(self, items):
        self.items = items
        self.position = 0
        self.depth = 0

    def peek(self):
        if self.position < len(self.items):
            return self.items[self.position]
        return None, None

    def take(self, *kinds):
        kind, text = self.peek()
        if kind not in kinds:
            raise UsageError("bad query")
        self.position += 1
        return text

    def accept(self, kind, text):
        if self.peek() == (kind, text):
            self.position += 1
            return True
        return False

    def or_expr(self):
        parts = [self.and_expr()]
        while self.accept("word", "or"):
            parts.append(self.and_expr())
        return lambda i, all_: any(p(i, all_) for p in parts)

    def and_expr(self):
        parts = [self.unary()]
        while self.accept("word", "and"):
            parts.append(self.unary())
        return lambda i, all_: all(p(i, all_) for p in parts)

    def unary(self):
        self.depth += 1
        if self.depth > _MAX_DEPTH:
            raise UsageError("query nested too deeply")
        if self.accept("word", "not"):
            inner = self.unary()
            result = lambda i, all_: not inner(i, all_)
        elif self.accept("paren", "("):
            result = self.or_expr()
            if not self.accept("paren", ")"):
                raise UsageError("missing )")
        else:
            field = self.take("word")
            op = self.take("op")
            result = comparison(field, op, self.take("word", "quoted"))
        self.depth -= 1
        return result


def parse_query(query):
    parser = _Parser(tokens(query))
    result = parser.or_expr()
    if parser.position != len(parser.items):
        raise UsageError("bad query")
    return result
