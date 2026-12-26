"""The conditions of discounts: tests joined by "and", "or" and parentheses."""
import operator
import re

import words
from errors import BadWord

OPERATORS = {"<": operator.lt, "<=": operator.le, "=": operator.eq,
             ">=": operator.ge, ">": operator.gt}


def parse(text, known):
    """A predicate over a stay. known maps "category", "season", "extra" to names."""
    tokens = re.findall(r"[()]|<=|>=|<|>|=|[^\s()<>=]+", text)
    position = 0

    def take():
        nonlocal position
        if position >= len(tokens):
            raise BadWord(text)
        position += 1
        return tokens[position - 1]

    def peek():
        return tokens[position] if position < len(tokens) else None

    def chain(word, part, combine):
        parts = [part()]
        while peek() == word:
            take()
            parts.append(part())
        if len(parts) == 1:
            return parts[0]
        return lambda stay: combine(p(stay) for p in parts)

    def either():
        return chain("or", both, any)

    def both():
        return chain("and", test, all)

    def test():
        word = take()
        if word == "(":
            inner = either()
            if take() != ")":
                raise BadWord(text)
            return inner
        if word in ("nights", "guests"):
            compare = OPERATORS.get(take())
            if compare is None:
                raise BadWord(text)
            limit = words.integer(take())
            return lambda stay: compare(getattr(stay, word), limit)
        if word in known:
            if take() != "is":
                raise BadWord(text)
            wanted = words.name(take())
            if wanted not in known[word]:
                raise BadWord(text)
            if word == "extra":
                return lambda stay: wanted in stay.extra_names
            return lambda stay: getattr(stay, word) == wanted
        raise BadWord(text)

    if take() != "when":
        raise BadWord(text)
    try:
        result = either()
    except RecursionError:
        raise BadWord(text)
    if position != len(tokens):
        raise BadWord(text)
    return result
