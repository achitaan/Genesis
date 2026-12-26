"""Conditions of discounts: tests joined by "and", "or" and parentheses.

A condition is parsed into a function that takes a StayFacts and returns
whether the condition holds.
"""

import operator
import re
from collections import namedtuple

from words import parse_integer, parse_name

# season is that of the first night, extras the names of the booked extras.
StayFacts = namedtuple("StayFacts", "nights guests category season extras")

OPERATORS = {
    "<": operator.lt,
    "<=": operator.le,
    "=": operator.eq,
    ">=": operator.ge,
    ">": operator.gt,
}
TOKEN = re.compile(r"[ \t]*(<=|>=|[<>=()]|[a-z0-9-]+)")


def parse_condition(text, defined):
    """Parses text; defined maps "category", "season" and "extra" to the names
    known so far. Raises ValueError if the condition is faulty."""
    parser = _Parser(_tokens(text), defined)
    condition = parser.any_of()
    if parser.peek() is not None:
        raise ValueError(text)
    return condition


def _tokens(text):
    text = text.rstrip(" \t")
    tokens = []
    position = 0
    while position < len(text):
        match = TOKEN.match(text, position)
        if not match:
            raise ValueError(text)
        tokens.append(match[1])
        position = match.end()
    return tokens


class _Parser:
    def __init__(self, tokens, defined):
        self.tokens = tokens
        self.position = 0
        self.defined = defined

    def peek(self):
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return None

    def next(self):
        token = self.peek()
        if token is None:
            raise ValueError("condition ends too early")
        self.position += 1
        return token

    def expect(self, wanted):
        if self.next() != wanted:
            raise ValueError("expected " + wanted)

    def any_of(self):
        parts = [self.all_of()]
        while self.peek() == "or":
            self.next()
            parts.append(self.all_of())
        return lambda facts: any(part(facts) for part in parts)

    def all_of(self):
        parts = [self.test()]
        while self.peek() == "and":
            self.next()
            parts.append(self.test())
        return lambda facts: all(part(facts) for part in parts)

    def test(self):
        word = self.next()
        if word == "(":
            condition = self.any_of()
            self.expect(")")
            return condition
        if word in ("nights", "guests"):
            compare = OPERATORS.get(self.next())
            if compare is None:
                raise ValueError("expected an operator")
            number = parse_integer(self.next())
            return lambda facts: compare(getattr(facts, word), number)
        if word in self.defined:
            self.expect("is")
            name = parse_name(self.next())
            if name not in self.defined[word]:
                raise ValueError("not defined: " + name)
            if word == "extra":
                return lambda facts: name in facts.extras
            return lambda facts: getattr(facts, word) == name
        raise ValueError("no such test: " + word)
