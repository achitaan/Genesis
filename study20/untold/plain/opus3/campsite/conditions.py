"""Conditions of discounts: tests joined by "and", "or" and parentheses."""

import operator
import re

from words import BadForm, parse_integer, parse_name

COMPARISONS = {
    "<": operator.lt,
    "<=": operator.le,
    "=": operator.eq,
    ">=": operator.ge,
    ">": operator.gt,
}
TOKEN = re.compile(r"[ \t]*([()]|[<>]=?|=|[^ \t()<>=]+)")


def parse_condition(text, categories, seasons, extras):
    """Return a function that tells for a Stay whether the condition holds.

    The three collections hold the names that the condition may use.
    """
    return _Parser(text, {"category": categories, "season": seasons, "extra": extras}).parse()


class _Parser:
    def __init__(self, text, known_names):
        self.tokens = TOKEN.findall(text)
        self.position = 0
        self.known_names = known_names

    def parse(self):
        condition = self.alternatives()
        if self.peek() is not None:
            raise BadForm(self.peek())
        return condition

    def peek(self):
        return self.tokens[self.position] if self.position < len(self.tokens) else None

    def next(self):
        token = self.peek()
        if token is None:
            raise BadForm("the condition ends too early")
        self.position += 1
        return token

    def expect(self, token):
        if self.next() != token:
            raise BadForm(f"{token} expected")

    def alternatives(self):
        parts = self.joined_by("or", self.conjunction)
        return lambda stay: any(part(stay) for part in parts)

    def conjunction(self):
        parts = self.joined_by("and", self.operand)
        return lambda stay: all(part(stay) for part in parts)

    def joined_by(self, word, parse_part):
        parts = [parse_part()]
        while self.peek() == word:
            self.next()
            parts.append(parse_part())
        return parts

    def operand(self):
        token = self.next()
        if token == "(":
            condition = self.alternatives()
            self.expect(")")
            return condition
        if token in ("nights", "guests"):
            return self.number_test(token)
        if token in self.known_names:
            return self.name_test(token)
        raise BadForm(token)

    def number_test(self, attribute):
        compare = COMPARISONS.get(self.next())
        if compare is None:
            raise BadForm("comparison expected")
        limit = parse_integer(self.next())
        return lambda stay: compare(getattr(stay, attribute), limit)

    def name_test(self, kind):
        self.expect("is")
        name = parse_name(self.next())
        if name not in self.known_names[kind]:
            raise BadForm(name)
        if kind == "category":
            return lambda stay: stay.category.name == name
        if kind == "season":
            return lambda stay: stay.first_season == name
        return lambda stay: any(extra.name == name for extra, _ in stay.extras)
