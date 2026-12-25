"""The conditions of discounts: a small language of tests joined by and, or."""

import operator
import re

from words import WordError, parse_integer, parse_name

TOKEN = re.compile(r"\s*(<=|>=|[<>=()]|[a-z0-9-]+)")
COMPARISONS = {"<": operator.lt, "<=": operator.le, "=": operator.eq,
               ">=": operator.ge, ">": operator.gt}


def parse_condition(text, site):
    """Return a function (site, category, stay) -> bool."""
    return _Parser(text.strip(), site).parse()


class _Parser:
    def __init__(self, text, site):
        self.site = site
        self.tokens = []
        position = 0
        while position < len(text):
            match = TOKEN.match(text, position)
            if not match:
                raise WordError(text)
            self.tokens.append(match[1])
            position = match.end()
        self.tokens.reverse()

    def peek(self):
        return self.tokens[-1] if self.tokens else ""

    def take(self):
        if not self.tokens:
            raise WordError("the condition ends too early")
        return self.tokens.pop()

    def expect(self, token):
        if self.take() != token:
            raise WordError(f"{token} expected")

    def parse(self):
        condition = self.alternatives()
        if self.tokens:
            raise WordError(self.peek())
        return condition

    def alternatives(self):
        parts = [self.conjunction()]
        while self.peek() == "or":
            self.take()
            parts.append(self.conjunction())
        return lambda *case: any(part(*case) for part in parts)

    def conjunction(self):
        parts = [self.test()]
        while self.peek() == "and":
            self.take()
            parts.append(self.test())
        return lambda *case: all(part(*case) for part in parts)

    def test(self):
        token = self.take()
        if token == "(":
            inner = self.alternatives()
            self.expect(")")
            return inner
        if token in ("nights", "guests"):
            return self.comparison(token)
        return self.name_test(token)

    def comparison(self, subject):
        compare = COMPARISONS.get(self.take())
        if compare is None:
            raise WordError("comparison expected")
        limit = parse_integer(self.take())
        return lambda site, category, stay: compare(getattr(stay, subject), limit)

    def name_test(self, subject):
        known = {"category": self.site.categories, "season": self.site.seasons,
                 "extra": self.site.extras}
        if subject not in known:
            raise WordError(subject)
        self.expect("is")
        name = parse_name(self.take())
        if name not in known[subject]:
            raise WordError(name)
        if subject == "category":
            return lambda site, category, stay: category.name == name
        if subject == "season":
            return lambda site, category, stay: site.season_of(stay.arrival).name == name
        return lambda site, category, stay: name in stay.extras
