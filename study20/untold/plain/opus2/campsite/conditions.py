"""The conditions of discounts: parsing them and testing them for a stay."""
import operator
import re

from words import parse_integer

OPERATORS = {"<": operator.lt, "<=": operator.le, "=": operator.eq,
             ">=": operator.ge, ">": operator.gt}


def separate_symbols(text):
    """Puts blanks around parentheses and operators, where they may be left out."""
    return re.sub(r"<=|>=|[<=>()]", r" \g<0> ", text)


def parse_condition(words, known):
    """Turns the words of a condition into a function that takes a Stay and returns a truth value.

    known has the defined names for each of "category", "season" and "extra".
    Raises ValueError if the condition is faulty.
    """
    parser = _Parser(words, known)
    condition = parser.alternatives()
    if parser.words:
        raise ValueError("words after the condition")
    return condition


class _Parser:
    def __init__(self, words, known):
        self.words = list(words)
        self.known = known

    def _next(self):
        if not self.words:
            raise ValueError("the condition is not complete")
        return self.words.pop(0)

    def _series(self, part, word, combine):
        parts = [part()]
        while self.words and self.words[0] == word:
            self._next()
            parts.append(part())
        return lambda stay: combine(test(stay) for test in parts)

    def alternatives(self):
        return self._series(self._conjunction, "or", any)

    def _conjunction(self):
        return self._series(self._test, "and", all)

    def _test(self):
        word = self._next()
        if word == "(":
            inner = self.alternatives()
            if self._next() != ")":
                raise ValueError("parenthesis not closed")
            return inner
        if word in ("nights", "guests"):
            compare = OPERATORS.get(self._next())
            if compare is None:
                raise ValueError("no operator")
            number = parse_integer(self._next())
            return lambda stay: compare(getattr(stay, word), number)
        if word in self.known:
            if self._next() != "is":
                raise ValueError("'is' is missing")
            name = self._next()
            if name not in self.known[word]:
                raise ValueError("not defined")
            return {
                "category": lambda stay: stay.category.name == name,
                "season": lambda stay: stay.first_season == name,
                "extra": lambda stay: any(extra == name for extra, _ in stay.extras),
            }[word]
        raise ValueError("no test")
