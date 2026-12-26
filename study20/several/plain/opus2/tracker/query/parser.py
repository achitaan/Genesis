"""Reading queries. The result is a condition: a function of the project and an issue."""

from errors import UsageError
from query.comparisons import build_comparison
from query.lexer import END, OPERATOR, PARENTHESIS, QUOTED, WORD, Token, tokenize

_OPENING, _CLOSING = Token(PARENTHESIS, "("), Token(PARENTHESIS, ")")
_AND, _OR, _NOT = Token(WORD, "and"), Token(WORD, "or"), Token(WORD, "not")


def parse_query(text):
    return _Parser(tokenize(text)).query()


def everything(project, issue):
    """The condition of a missing query."""
    return True


class _Parser:
    def __init__(self, tokens):
        self._tokens = tokens
        self._position = 0

    def query(self):
        condition = self._joined_by_or()
        if self._tokens[self._position].kind != END:
            raise UsageError("the query goes on after its end")
        return condition

    def _take(self):
        token = self._tokens[self._position]
        if token.kind == END:
            raise UsageError("the query ends too early")
        self._position += 1
        return token

    def _take_if(self, token):
        if self._tokens[self._position] != token:
            return False
        self._position += 1
        return True

    def _joined_by_or(self):
        parts = [self._joined_by_and()]
        while self._take_if(_OR):
            parts.append(self._joined_by_and())
        return lambda project, issue: any(part(project, issue) for part in parts)

    def _joined_by_and(self):
        parts = [self._negated()]
        while self._take_if(_AND):
            parts.append(self._negated())
        return lambda project, issue: all(part(project, issue) for part in parts)

    def _negated(self):
        if self._take_if(_NOT):
            inner = self._negated()
            return lambda project, issue: not inner(project, issue)
        if self._take_if(_OPENING):
            inner = self._joined_by_or()
            if not self._take_if(_CLOSING):
                raise UsageError("a parenthesis is not closed")
            return inner
        return self._comparison()

    def _comparison(self):
        field, sign, value = self._take(), self._take(), self._take()
        if field.kind != WORD or sign.kind != OPERATOR or value.kind not in (WORD, QUOTED):
            raise UsageError("a comparison is FIELD OP VALUE")
        return build_comparison(field.text, sign.text, value.text)
