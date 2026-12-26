"""The conditions of discounts.

parse_condition turns the text into a function that takes the Facts of a stay
and tells whether the condition holds.
"""
import operator
import re
from collections import namedtuple

from words import parse_integer

# season is the one of the first night, extras a collection of names
Facts = namedtuple("Facts", "nights guests category season extras")

OPERATORS = {"<": operator.lt, "<=": operator.le, "=": operator.eq,
             ">=": operator.ge, ">": operator.gt}
TOKEN = re.compile(r"[ \t]*(<=|>=|[<>=()]|[^ \t<>=()]+)")


def parse_condition(text, categories, seasons, extras):
    """Raises ValueError if the text is no condition or uses unknown names."""
    names = {"category": categories, "season": seasons, "extra": extras}
    return _Parser(TOKEN.findall(text), names).parse()


class _Parser:
    def __init__(self, tokens, names):
        self.tokens = tokens
        self.names = names
        self.position = 0

    def parse(self):
        condition = self._any_of()
        if self.position != len(self.tokens):
            raise ValueError("text after the condition")
        return condition

    def _peek(self):
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return None

    def _next(self):
        token = self._peek()
        if token is None:
            raise ValueError("condition is incomplete")
        self.position += 1
        return token

    def _any_of(self):
        parts = self._joined_by("or", self._all_of)
        return lambda facts: any(part(facts) for part in parts)

    def _all_of(self):
        parts = self._joined_by("and", self._single)
        return lambda facts: all(part(facts) for part in parts)

    def _joined_by(self, word, parse_part):
        parts = [parse_part()]
        while self._peek() == word:
            self.position += 1
            parts.append(parse_part())
        return parts

    def _single(self):
        token = self._next()
        if token == "(":
            condition = self._any_of()
            if self._next() != ")":
                raise ValueError(") expected")
            return condition
        if token in ("nights", "guests"):
            return self._number_test(token)
        if token in self.names:
            return self._name_test(token)
        raise ValueError(token)

    def _number_test(self, field):
        sign = self._next()
        if sign not in OPERATORS:
            raise ValueError(sign)
        compare = OPERATORS[sign]
        limit = parse_integer(self._next())
        return lambda facts: compare(getattr(facts, field), limit)

    def _name_test(self, field):
        if self._next() != "is":
            raise ValueError("is expected")
        name = self._next()
        if name not in self.names[field]:
            raise ValueError(name)
        if field == "extra":
            return lambda facts: name in facts.extras
        return lambda facts: getattr(facts, field) == name
