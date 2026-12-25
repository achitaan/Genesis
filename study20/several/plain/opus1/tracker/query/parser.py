"""Reads queries.

A query becomes a function that takes the tracker and an issue and returns
whether the issue is found.
"""

import re

from query.comparisons import make_comparison

SPACE = re.compile(r"\s*")
WORD = re.compile(r"[A-Za-z0-9_.-]+")
QUOTED = re.compile(r'"([^"]*)"')
OPERATOR = re.compile(r"!=|<=|>=|[=~<>]")


def parse_query(text):
    """Raises ValueError if text is not a query."""
    parser = _Parser(text)
    condition = parser.alternatives()
    parser.expect_end()
    return condition


class _Parser:
    def __init__(self, text):
        self._text = text
        self._position = 0

    def _take(self, pattern):
        """Takes the next part if it matches; returns the match or None."""
        self._position = SPACE.match(self._text, self._position).end()
        match = pattern.match(self._text, self._position)
        if match:
            self._position = match.end()
        return match

    def _take_word(self, wanted):
        """Takes the next part if it is the word wanted."""
        start = self._position
        match = self._take(WORD)
        if match and match[0] == wanted:
            return True
        self._position = start
        return False

    def _take_sign(self, sign):
        return self._take(re.compile(re.escape(sign))) is not None

    def _fail(self, wanted):
        raise ValueError(f"{wanted} expected at {self._text[self._position:]!r}")

    def expect_end(self):
        self._take(SPACE)
        if self._position < len(self._text):
            self._fail("the end of the query")

    def alternatives(self):
        parts = [self._conjunction()]
        while self._take_word("or"):
            parts.append(self._conjunction())
        return lambda tracker, issue: any(part(tracker, issue) for part in parts)

    def _conjunction(self):
        parts = [self._negation()]
        while self._take_word("and"):
            parts.append(self._negation())
        return lambda tracker, issue: all(part(tracker, issue) for part in parts)

    def _negation(self):
        negated = False
        while self._take_word("not"):
            negated = not negated
        condition = self._primary()
        return lambda tracker, issue: condition(tracker, issue) != negated

    def _primary(self):
        if self._take_sign("("):
            condition = self.alternatives()
            if not self._take_sign(")"):
                self._fail("`)`")
            return condition
        field = self._take(WORD) or self._fail("a field")
        operator = self._take(OPERATOR) or self._fail("an operator")
        return make_comparison(field[0], operator[0], self._value())

    def _value(self):
        quoted = self._take(QUOTED)
        if quoted:
            return quoted[1]
        word = self._take(WORD) or self._fail("a value")
        return word[0]
