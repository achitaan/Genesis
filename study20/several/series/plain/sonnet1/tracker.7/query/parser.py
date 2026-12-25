"""Builds the condition of a query from its text."""

from errors import UsageError
from query import lexer
from query.conditions import AllOf, AnyOf, Condition, Not, comparison
from query.lexer import Token, tokenize


class Parser:
    def __init__(self, query: str) -> None:
        self.tokens = tokenize(query)
        self.position = 0

    def parse(self) -> Condition:
        condition = self._any_of()
        if self._next().kind != lexer.END:
            raise UsageError("something follows the query")
        return condition

    def _next(self) -> Token:
        """The next token, which is passed unless it is the END."""
        token = self.tokens[self.position]
        if token.kind != lexer.END:
            self.position += 1
        return token

    def _accept(self, kind: str, text: str) -> bool:
        """Passes the next token if it is this one."""
        token = self.tokens[self.position]
        if token.kind != kind or token.text != text:
            return False
        self.position += 1
        return True

    def _any_of(self) -> Condition:
        parts = [self._all_of()]
        while self._accept(lexer.WORD, "or"):
            parts.append(self._all_of())
        return parts[0] if len(parts) == 1 else AnyOf(parts)

    def _all_of(self) -> Condition:
        parts = [self._negated()]
        while self._accept(lexer.WORD, "and"):
            parts.append(self._negated())
        return parts[0] if len(parts) == 1 else AllOf(parts)

    def _negated(self) -> Condition:
        if self._accept(lexer.WORD, "not"):
            return Not(self._negated())
        if self._accept(lexer.PARENTHESIS, "("):
            inner = self._any_of()
            if not self._accept(lexer.PARENTHESIS, ")"):
                raise UsageError("a parenthesis in the query is not closed")
            return inner
        return self._comparison()

    def _comparison(self) -> Condition:
        field = self._next()
        operator = self._next()
        value = self._next()
        if field.kind != lexer.WORD or operator.kind != lexer.OPERATOR:
            raise UsageError("a comparison is missing in the query")
        if value.kind not in (lexer.WORD, lexer.QUOTED):
            raise UsageError("a value is missing in the query")
        return comparison(field.text, operator.text, value.text)


def parse_query(query: str) -> Condition:
    """The condition of a query; raises UsageError if the query is wrong."""
    return Parser(query).parse()
